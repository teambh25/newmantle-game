# Testing Rules

These rules decide **what to verify and how**. They are not a pytest tutorial.

## 1. Test the specification, not the implementation

- Prioritize code that has real logic and complexity: core domain logic and exception handling.
- Skip unit tests for simple delegation or mapping code with no branches or business rules. Plain CRUD is low priority.
- Assert only on what the public interface produces: return values, final state, and side effects that leave the system. Do not assert on internal call order or counts, private functions, or intermediate values.
- Avoid tests that lower refactoring resistance, such as asserting the exact wording of error messages.
- Litmus test: *"If I change only the internals and keep the behavior, does this test break?"* If yes, it tests the implementation.
- Name tests after behavior: `test_expired_token_is_rejected`, not `test_validate_calls_decode_then_checks_exp`.
- If it is unclear what the core business logic is, ask before writing tests instead of testing everything.

## 2. Prefer unit tests; use integration tests only where needed

- Where possible, extract logic into pure functions and unit-test those.
- When an algorithm lives inside an I/O class, extract it into a function that takes the I/O as a parameter (e.g. `is_available: Callable[[int], bool]`) and test that function directly.
- Use integration tests only for problems that can be caught only with a real DB or external API (queries, Redis scripts, serialization, wiring between modules).
- A test that becomes too complex is a signal to extract a pure function or a separate object, not to add more setup.

## 3. Duplicated tests are a signal to refactor

- If tests repeat because several modules or services verify the same shared logic, extract that logic into a common module or function.
- Verify the detailed behavior once, at the extracted location. Higher layers keep only a few core cases that confirm the wiring.
- Scope assertions to what the unit under test owns. For behavior owned by a collaborator, check only the essentials.
- If the logic is not business-critical, extraction only adds implementation cost. Weigh it carefully before extracting.

## 4. See it fail first, and verify with mutation

- When a bug appears, do not fix the production code right away. First write a failing test that reproduces the bug, then fix it.
- When adding tests to code that already works but was untested, deliberately break a condition (`>` ↔ `>=`, `and` ↔ `or`), a boundary, or a return value in the implementation. Confirm a test catches it, then revert.
- If a mutation changes no observable behavior, the code is likely redundant: simplify the code instead of adding tests.
- Watch for hollow tests that always pass:
  - no assert, or asserting the value a stub just returned
  - code inside `pytest.raises` that ends before the exception is raised
  - overly broad matching such as `pytest.raises(Exception)`, or no `match` when several causes raise the same type

## 5. Distinguish mocks from stubs

- Unless a realistic environment is truly required, use mocks and stubs actively, even in integration tests.

| | Stub | Mock |
|---|---|---|
| Purpose | Supplies incoming data (queries) | Verifies outgoing side effects |
| Assertion | Never assert on its calls; assert only on results/state | Assert that it was called, and with what |
| Examples | Lookup results, external API responses, config values | Payments, sending email, external writes |

- Use mocks only for important side effects that leave the system. Do not verify calls between internal collaborators (violates rule 1).
- Prefer `mocker` (pytest-mock) over the `@patch` decorator.

## 6. Keep tests independent and deterministic

- Isolate tests from row order, the current time, random values, and the external environment so results never vary.
  - Time: inject `now` (or the date) as an argument, or freeze it.
  - Ordering: do not assert on the order of sets, dicts, or DB/Redis results; sort them or compare as sets.
- Tests must not share state. Build fresh data via fixtures, and put fixtures shared across files in `conftest.py`.
- Running a single test and running the full suite must give the same result.

## pytest conventions

- Group inputs for the same behavior with `@pytest.mark.parametrize` and add `ids` so a failing case is identifiable.
- Mark async tests with `@pytest.mark.asyncio`.

## Checklist

- [ ] Does it survive internal-only changes?
- [ ] Does it target core business logic?
- [ ] Are mock assertions used only for outgoing side effects?
- [ ] Is it independent of time, randomness, ordering, and environment?
- [ ] Have I seen it fail at least once?
