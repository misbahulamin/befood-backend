# Spec Delta

## ADDED Requirements

### Requirement: Long meal-block wrapper uses the shared cron runtime
The long meal-block wrapper MUST resolve the project virtualenv Python, run its management command from the project root, append output to a project log, and use a non-blocking lock when flock is available. A missing interpreter MUST exit non-zero. A busy lock MUST NOT start a second command. The script MUST use LF line endings.

#### Scenario: Successful run logs the interpreter
- **WHEN** the wrapper runs with a valid virtualenv
- **THEN** the log includes the absolute Python path and the command output

#### Scenario: Lock is already held
- **WHEN** another invocation already holds the wrapper lock
- **THEN** the second invocation does not start another management command
