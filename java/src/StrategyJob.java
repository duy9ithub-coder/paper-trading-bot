import org.apache.flink.api.common.functions.MapFunction;
import org.apache.flink.api.common.state.ListState;
import org.apache.flink.api.common.state.ListStateDescriptor;
import org.apache.flink.api.common.state.ValueState;
import org.apache.flink.api.common.state.ValueStateDescriptor;
import org.apache.flink.api.java.tuple.Tuple3;
import org.apache.flink.configuration.Configuration;
import org.apache.flink.streaming.api.datastream.DataStream;
import org.apache.flink.streaming.api.environment.StreamExecutionEnvironment;
import org.apache.flink.streaming.api.functions.KeyedProcessFunction;
import org.apache.flink.streaming.api.functions.sink.SinkFunction;
import org.apache.flink.util.Collector;

import java.io.BufferedWriter;
import java.io.FileWriter;
import java.nio.file.Files;
import java.nio.file.Paths;
import java.time.Instant;
import java.util.ArrayList;
import java.util.List;
import java.util.Locale;

/**
 * Ban Java DataStream cua job Flink Topic 4 — CUNG thuat toan voi flink_job.py
 * (PyFlink): MA Crossover (SMA20/SMA50), RSI(14) Wilder su kien cat nguong
 * 30/70, Bollinger Bands(20, 2 sigma) hoi quy ve trung binh.
 * Trang thai nam trong KeyedProcessFunction (ListState/ValueState), khoa = symbol.
 * Ho tro 2 mode qua dinh dang CSV dau vao:
 *   - crypto: data/btc_1m.csv          (cot t,open,..., symbol mac dinh BTC)
 *   - stocks: data/stocks/all_stocks.csv (them cot symbol o dau, keyBy theo ma)
 * Chay bang LocalStreamEnvironment (mini-cluster trong JVM):
 *   java -cp classes:flink/lib/* StrategyJob [csv_in] [signals_out]
 */
public class StrategyJob {

    public static class ParseCandle implements MapFunction<String, Tuple3<String, Long, Double>> {
        @Override
        public Tuple3<String, Long, Double> map(String line) {
            String[] p = line.split(",");
            // 2 dinh dang:
            //  - crypto:  t,open,high,low,close,volume           -> symbol = BTC
            //  - stocks:  symbol,t,open,high,low,close,volume   -> symbol o cot 0
            try {
                return Tuple3.of("BTC", Long.parseLong(p[0]), Double.parseDouble(p[4]));
            } catch (NumberFormatException e) {
                return Tuple3.of(p[0], Long.parseLong(p[1]), Double.parseDouble(p[5]));
            }
        }
    }

    public static class StrategyFunction
            extends KeyedProcessFunction<String, Tuple3<String, Long, Double>, String> {

        private transient ListState<Double> closes;
        private transient ValueState<Double> prevDiff;
        private transient ValueState<Double> rsiPrevClose;
        private transient ValueState<Double> rsiAvgGain;
        private transient ValueState<Double> rsiAvgLoss;
        private transient ValueState<Long> rsiSeedN;
        private transient ValueState<Double> rsiSeedGain;
        private transient ValueState<Double> rsiSeedLoss;
        private transient ValueState<Double> rsiPrev;
        private transient ValueState<Boolean> bbPrevBelow;
        private transient ValueState<Boolean> bbPrevAbove;

        @Override
        public void open(Configuration cfg) {
            closes = getRuntimeContext().getListState(new ListStateDescriptor<>("closes", Double.class));
            prevDiff = getRuntimeContext().getState(new ValueStateDescriptor<>("prev_diff", Double.class));
            rsiPrevClose = getRuntimeContext().getState(new ValueStateDescriptor<>("rsi_prev_close", Double.class));
            rsiAvgGain = getRuntimeContext().getState(new ValueStateDescriptor<>("rsi_avg_gain", Double.class));
            rsiAvgLoss = getRuntimeContext().getState(new ValueStateDescriptor<>("rsi_avg_loss", Double.class));
            rsiSeedN = getRuntimeContext().getState(new ValueStateDescriptor<>("rsi_seed_n", Long.class));
            rsiSeedGain = getRuntimeContext().getState(new ValueStateDescriptor<>("rsi_seed_gain", Double.class));
            rsiSeedLoss = getRuntimeContext().getState(new ValueStateDescriptor<>("rsi_seed_loss", Double.class));
            rsiPrev = getRuntimeContext().getState(new ValueStateDescriptor<>("rsi_prev", Double.class));
            bbPrevBelow = getRuntimeContext().getState(new ValueStateDescriptor<>("bb_prev_below", Boolean.class));
            bbPrevAbove = getRuntimeContext().getState(new ValueStateDescriptor<>("bb_prev_above", Boolean.class));
        }

        private void emit(Collector<String> out, String symbol, long ts, String strategy,
                          String side, double price, String details) {
            String iso = Instant.ofEpochSecond(ts).toString();
            out.collect(String.format(Locale.US,
                "{\"ts\": %d, \"iso\": \"%s\", \"symbol\": \"%s\", \"strategy\": \"%s\", \"side\": \"%s\", \"price\": %.2f, \"details\": {%s}}",
                ts, iso, symbol, strategy, side, price, details));
        }

        @Override
        public void processElement(Tuple3<String, Long, Double> v, Context ctx, Collector<String> out)
                throws Exception {
            long ts = v.f1;
            double close = v.f2;

            List<Double> cl = new ArrayList<>();
            for (Double d : closes.get()) cl.add(d);
            cl.add(close);
            if (cl.size() > 50) cl = new ArrayList<>(cl.subList(cl.size() - 50, cl.size()));
            closes.clear();
            closes.addAll(cl);

            // ---------- MA Crossover ----------
            if (cl.size() >= 50) {
                double sma20 = 0, sma50 = 0;
                for (int i = cl.size() - 20; i < cl.size(); i++) sma20 += cl.get(i);
                sma20 /= 20.0;
                for (double d : cl) sma50 += d;
                sma50 /= 50.0;
                double diff = sma20 - sma50;
                Double prev = prevDiff.value();
                if (prev != null) {
                    if (prev <= 0 && diff > 0) {
                        emit(out, ctx.getCurrentKey(), ts, "MA", "BUY", close,
                            String.format(Locale.US, "\"sma20\": %.2f, \"sma50\": %.2f", sma20, sma50));
                    } else if (prev >= 0 && diff < 0) {
                        emit(out, ctx.getCurrentKey(), ts, "MA", "SELL", close,
                            String.format(Locale.US, "\"sma20\": %.2f, \"sma50\": %.2f", sma20, sma50));
                    }
                }
                prevDiff.update(diff);
            }

            // ---------- RSI(14) Wilder, su kien cat nguong ----------
            Double prevClose = rsiPrevClose.value();
            if (prevClose != null) {
                double change = close - prevClose;
                double gain = Math.max(change, 0.0);
                double loss = Math.max(-change, 0.0);
                Double avgGain = rsiAvgGain.value();
                if (avgGain == null) {
                    long n = (rsiSeedN.value() == null ? 0L : rsiSeedN.value()) + 1;
                    double g = (rsiSeedGain.value() == null ? 0.0 : rsiSeedGain.value()) + gain;
                    double l = (rsiSeedLoss.value() == null ? 0.0 : rsiSeedLoss.value()) + loss;
                    rsiSeedN.update(n);
                    rsiSeedGain.update(g);
                    rsiSeedLoss.update(l);
                    if (n == 14) {
                        rsiAvgGain.update(g / 14.0);
                        rsiAvgLoss.update(l / 14.0);
                    }
                } else {
                    double avgLoss = rsiAvgLoss.value();
                    rsiAvgGain.update((avgGain * 13.0 + gain) / 14.0);
                    rsiAvgLoss.update((avgLoss * 13.0 + loss) / 14.0);
                }
                avgGain = rsiAvgGain.value();
                Double avgLoss = rsiAvgLoss.value();
                if (avgGain != null) {
                    double rsi = (avgLoss == 0.0) ? 100.0
                        : 100.0 - 100.0 / (1.0 + avgGain / avgLoss);
                    Double prevRsi = rsiPrev.value();
                    if (prevRsi != null) {
                        if (prevRsi <= 30.0 && rsi > 30.0) {
                            emit(out, ctx.getCurrentKey(), ts, "RSI", "BUY", close,
                                String.format(Locale.US, "\"rsi\": %.2f, \"prev_rsi\": %.2f", rsi, prevRsi));
                        } else if (prevRsi >= 70.0 && rsi < 70.0) {
                            emit(out, ctx.getCurrentKey(), ts, "RSI", "SELL", close,
                                String.format(Locale.US, "\"rsi\": %.2f, \"prev_rsi\": %.2f", rsi, prevRsi));
                        }
                    }
                    rsiPrev.update(rsi);
                }
            }
            rsiPrevClose.update(close);

            // ---------- Bollinger Bands (20, 2 sigma) ----------
            if (cl.size() >= 20) {
                List<Double> w = cl.subList(cl.size() - 20, cl.size());
                double mid = 0;
                for (double d : w) mid += d;
                mid /= 20.0;
                double var = 0;
                for (double d : w) var += (d - mid) * (d - mid);
                double sd = Math.sqrt(var / 20.0);
                double upper = mid + 2.0 * sd;
                double lower = mid - 2.0 * sd;
                boolean prevBelow = Boolean.TRUE.equals(bbPrevBelow.value());
                boolean prevAbove = Boolean.TRUE.equals(bbPrevAbove.value());
                if (prevBelow && close >= lower) {
                    emit(out, ctx.getCurrentKey(), ts, "BB", "BUY", close,
                        String.format(Locale.US, "\"mid\": %.2f, \"upper\": %.2f, \"lower\": %.2f", mid, upper, lower));
                } else if (prevAbove && close <= upper) {
                    emit(out, ctx.getCurrentKey(), ts, "BB", "SELL", close,
                        String.format(Locale.US, "\"mid\": %.2f, \"upper\": %.2f, \"lower\": %.2f", mid, upper, lower));
                }
                bbPrevBelow.update(close < lower);
                bbPrevAbove.update(close > upper);
            }
        }
    }

    public static class JsonlFileSink implements SinkFunction<String> {
        private final String path;
        private transient BufferedWriter writer;

        public JsonlFileSink(String path) {
            this.path = path;
        }

        @Override
        public void invoke(String value, Context context) throws Exception {
            if (writer == null) {
                writer = new BufferedWriter(new FileWriter(path, false));
            }
            writer.write(value);
            writer.newLine();
            writer.flush();
        }

        @Override
        public void finish() throws Exception {
            if (writer != null) writer.close();
        }
    }

    public static void main(String[] args) throws Exception {
        String base = System.getenv().getOrDefault("TOPIC4_HOME", "/home/hatch/workspace/flink-topic4");
        String csvIn = args.length > 0 ? args[0] : base + "/data/btc_1m.csv";
        String out = args.length > 1 ? args[1] : base + "/output/signals.jsonl";

        List<String> lines = Files.readAllLines(Paths.get(csvIn));
        String header = lines.get(0);
        if (!header.startsWith("t,open") && !header.startsWith("symbol,t,open"))
            throw new IllegalArgumentException("header la: " + header);
        if (Paths.get(out).getParent() != null)
            Files.createDirectories(Paths.get(out).getParent());
        List<String> rows = lines.subList(1, lines.size());
        System.out.println("[job] " + rows.size() + " nen tu " + csvIn);

        StreamExecutionEnvironment env = StreamExecutionEnvironment.getExecutionEnvironment();
        env.setParallelism(1);
        DataStream<String> signals = env.fromCollection(rows)
            .map(new ParseCandle())
            .keyBy(x -> x.f0)
            .process(new StrategyFunction());
        signals.addSink(new JsonlFileSink(out));
        env.execute("flink-topic4-strategies");
        System.out.println("[job] xong -> " + out);
    }
}
