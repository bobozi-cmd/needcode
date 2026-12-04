# NeedCode Official QBank

This orphan branch (`QBank`) hosts the official NeedCode problem bank, decoupled from the CLI tool source on `main`.

## Structure

- `catalog.yaml`: index of all problems in this branch.
- `problems/<problem-id>/`:
  - `problem.yaml`: metadata, `pokeymans` environment spec, and build/test commands
  - `statement.md`: problem description
  - `starter/`: initial solution skeleton copied to user's workspace
  - `user_tests/`: starter unit test file copied to user's workspace
  - `verify_tests/`: hidden verification unit tests (never copied into workspace; injected transiently inside the container on `needcode submit`)
  - `reference/`: reference implementation (used for `needcode check-ut` and `needcode author verify`)
  - `hints.yaml`: optional static progressive hints (L1–L3)
