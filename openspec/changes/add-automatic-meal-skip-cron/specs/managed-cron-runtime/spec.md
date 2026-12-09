# Spec Delta

## ADDED Requirements

### Requirement: Meal-skip wrapper uses shared venv flock and logging

A dedicated wrapper under `scripts/cron/` for automatic low-balance meal skip MUST resolve absolute venv Python via the shared cron env helper, `cd` to the project root containing `manage.py`, append output under `logs/`, and use non-blocking flock under `tmp/locks/` when `flock` is available. Successful starts MUST log `PYTHON_BIN=` with the absolute interpreter path.

#### Scenario: Wrapper invokes management command with absolute Python

- **WHEN** the meal-skip wrapper runs successfully with a valid venv
- **THEN** it appends to its cron log and runs the meal-skip management command through the resolved absolute interpreter without calling bare `python`

#### Scenario: Lock busy exits cleanly

- **WHEN** another meal-skip wrapper instance holds the flock
- **THEN** the new instance exits without mutating deliveries and records a lock-busy style log line

### Requirement: Runtime gate uses meal-off cutoff plus ten minutes

The meal-skip management command invoked by the wrapper MUST self-gate on `MealOffSettings` timezone and lunch/dinner off times plus ten minutes so lunch and dinner passes become due independently. Before the gate, the command MUST exit without skipping meals.

#### Scenario: Early minute is a no-op

- **WHEN** the wrapper runs every minute but business time is before both lunch and dinner cutoff-plus-ten gates
- **THEN** no deliveries are skipped for either period

#### Scenario: Lunch and dinner gates are independent

- **WHEN** business time is after lunch cutoff plus ten minutes but still before dinner cutoff plus ten minutes
- **THEN** only the lunch skip pass may run and dinner slots are not skipped by that lunch pass
