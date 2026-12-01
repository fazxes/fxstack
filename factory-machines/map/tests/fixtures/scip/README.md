# SCIP indexes of the test fixtures

The tests never run a real indexer: a stand-in (`tests/fake_indexer.py`) copies these files. They were made by
the real indexers from copies of `../python`, `../ts`, and `../rust`, each a fresh `git init`:

    scip-python index --quiet --project-name repo --project-version 0 --cwd <copy> --output python.scip
    scip-typescript index --no-progress-bar --output ts.scip tsconfig.json
    CARGO_TARGET_DIR=<scratch> rust-analyzer scip <copy> --output rust.scip

Versions: scip-python 0.6.8, scip-typescript 0.5.2, rust-analyzer 1.95.0.
`sources.json` holds a hash of every fixture file they were made from; a test fails when a fixture changes,
so change a fixture only together with its index.
