#!/bin/bash
# Chay toan bo ban gop flink-topic4-merged:
#   1) (Tuy chon) chay lai job Flink cua B de phat lai signals.jsonl —
#      chi khi co JDK 17 + Flink 1.19.1 nhu tren may nay; neu khong, dung
#      san signals.jsonl da sao chep tu flink-topic4 (ket qua job that).
#   2) backtest_article.py  — che do article-faithful (logic goc bai).
#   3) backtest_merged.py   — ma tran plain/guarded/article + metrics
#                             + xuat JSON cho dashboard.
#   4) don_reentry.py + export_don_dashboard.py — chien luoc chinh
#      DON-REENTRY-NOWIN: chay lai + bo sung che do DON va nen BTC
#      1h/4h/1d vao du lieu dashboard.
#   5) Build dashboard (npm) -> dashboard/dist.
# Xem dashboard:  python3 -m http.server 8080 --directory dashboard/dist
set -e
cd "$(dirname "$0")"

JAVA_HOME_CAND="${JAVA_HOME:-$HOME/workspace/tools/jdk-17}"
FLINK_HOME="$HOME/workspace/tools/flink-1.19.1"
if [ -x "$JAVA_HOME_CAND/bin/java" ] && [ -d "$FLINK_HOME/lib" ]; then
  export JAVA_HOME="$JAVA_HOME_CAND"
  echo "== [1/5] Bien dich + chay lai job Flink (ban B) =="
  mkdir -p java/classes
  "$JAVA_HOME/bin/javac" -encoding UTF-8 -cp "$FLINK_HOME/lib/*" -d java/classes java/src/StrategyJob.java
  "$JAVA_HOME/bin/java" -cp "java/classes:$FLINK_HOME/lib/*" StrategyJob \
    data/btc_1m.csv output/signals.jsonl
  "$JAVA_HOME/bin/java" -cp "java/classes:$FLINK_HOME/lib/*" StrategyJob \
    data/stocks/all_stocks.csv output/stocks/signals.jsonl
else
  echo "== [1/5] Khong thay JDK/Flink — dung signals.jsonl co san (ket qua job Flink that cua ban B) =="
fi

echo "== [2/5] Backtest article-faithful (logic goc bai Gaddam) =="
python3 backtest_article.py

echo "== [3/5] Backtest ban gop + metrics + xuat du lieu dashboard =="
python3 backtest_merged.py

echo "== [4/5] Chien luoc chinh DON-REENTRY-NOWIN + xuat vao dashboard =="
python3 don_reentry.py
python3 export_don_dashboard.py

echo "== [5/5] Build dashboard =="
cd dashboard
if [ ! -d node_modules ]; then
  npm install
fi
npm run build
cd ..

echo "Xong. Mo dashboard: python3 -m http.server 8080 --directory dashboard/dist  ->  http://localhost:8080"
