# Environment for the screenshot server: separate databases, so real data is never touched.
export INLET_DB_USER=root INLET_DB_PASSWORD= INLET_DB_PORT=3307 INLET_META_DB=deck_meta INLET_DATA_DB=deck_data INLET_WATCHER=0
export INLET_DATA_DIR="$(pwd)/deck/_build/data"
