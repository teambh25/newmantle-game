# Testing Rules

## Running

```bash
# Full suite (from the repository root)
docker compose -f docker-compose.test.yml run --rm fastapi-test

# Single file
docker compose -f docker-compose.test.yml run --rm fastapi-test tests/unit/game/test_service.py -v
```

- Tools: pytest, pytest-asyncio, pytest-mock
- Layout: unit tests in `tests/unit/`, integration tests in `tests/integration/`

## Principles

### 0. Write tests before implementation (TDD)

- Always write a failing test before writing the implementation, then make it pass, then refactor.
- Code that Principle 1 exempts from unit tests is also exempt from this step.

### 1. Test the specification, not the implementation

- Prioritize code with real logic and complexity. Focus on core domain logic and exception handling.
- Skip unit tests for simple delegation or mapping code that has no branches or business rules. Plain CRUD is low priority.
- Avoid tests that hurt refactoring resistance, such as asserting the exact wording of error messages.

### 2. Prefer unit tests; use integration tests only where needed

- Where possible, extract logic into pure functions and unit-test those.
- Use integration tests only for problems that can be caught solely with a real DB or external API.
- If a test becomes too complex, treat it as a signal to extract a pure function or a separate object.

### 3. Duplicated tests are a signal to refactor

- If the same shared logic is verified repeatedly across modules or services, extract it into a common module or function.
- Verify the detailed behavior once, at the extracted location. Higher layers keep only a few core cases that confirm the wiring.
- If the logic is not business-critical, extraction only adds implementation cost. Weigh it carefully before extracting.

### 4. See it fail first, and verify with mutation

- When a bug appears, do not fix the production code right away. First write a failing test that reproduces the bug, then fix it.
- When adding tests to code that already works but was untested, deliberately break a condition (`>`, `and`, etc.) or a return value in the implementation. Confirm the test actually catches the change.

### 5. Distinguish mocks from stubs

- Unless a realistic environment is truly required, use mocks and stubs actively, even in integration tests.
- Use **stubs** for queries (reads): they only provide state, and their calls are not asserted.
- Use **mocks** only to verify important side effects that leave the system (payments, sending email, etc.).

### 6. Keep tests independent and deterministic

- Isolate tests from row order, the current time, random values, and the external environment so results never vary.
- Tests must not share state. Results must stay the same regardless of execution order.
