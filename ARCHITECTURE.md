# Architecture

This document records binding architectural rules for the integration. Where a
rule is machine-checkable, it is enforced by tests; do not weaken an enforcing
test without an explicit architecture decision.

## Single integration-wide Modbus I/O boundary

Every regular physical Modbus request of a config entry MUST run through exactly
one integration-owned `ModbusIO` instance.

```
Coordinator / Service / Entity / Diagnostics
        ↓
public Data Manager operation or ModbusIOBroker
        ↓
ModbusIO.atomic() / ModbusIO.execute()
        ↓
Transport session / register repository
        ↓
HA shared Modbus unit
```

### Ownership

1. `CoordinatorManager` constructs exactly one `ModbusIO` per config entry and
   injects the same instance into both `ModbusDataManager` instances. Data
   managers never create their own lock.
2. Only `ModbusDataManager` (regular reads, writes, read-backs, polls and
   reconnects) and `ModbusIOBroker` (cross-manager reconnect, diagnostics
   snapshot and shutdown) may call `ModbusIO.atomic()` or `ModbusIO.execute()`.
3. `ModbusIO` is deliberately non-reentrant. A composite operation uses one
   explicit `atomic()` block and the data manager's `*_locked` internals.
   Public nested I/O, including from child tasks, raises
   `NestedModbusIOError` instead of deadlocking.

### Forbidden access paths

Coordinators, entities, services, diagnostics, repair code and other
integration managers MUST NOT:

* import or instantiate `ModbusTransportSession`,
  `ModbusRegisterRepository`, `ModbusConnectionClient`,
  `MockModbusTcpClient` or `ModbusClientInterface`;
* access `._session`, `._repository`, `.client` or any other transport handle;
* call raw client operations such as `read_input_registers`,
  `read_holding_registers`, `read_discrete_inputs` or `read_coils`;
* acquire `ModbusIO` themselves.

They MUST use public data-manager operations (`poll_normal`, `poll_slow`,
`read_*`, `write_*`, `diagnostics_snapshot`) or `ModbusIOBroker`.

### Enforcement

`tests/unit/test_io_architecture.py` uses AST checks to verify that:

* only `CoordinatorManager` constructs `ModbusIO`;
* only the data manager and `ModbusIOBroker` acquire it;
* no layer above the data manager/modbus package reaches the transport
  internals or raw client methods;
* both data managers receive the exact same `self.io`;
* services, diagnostics, coordinators and entities stay on the public
  data-manager seam.

### Documented exclusion

The config-flow/setup temporary-unit probe is the only exclusion. It runs
before a config entry and Data Manager exist, and Home Assistant serializes
temporary units per connection. Every request after setup goes through the
data manager and therefore through `ModbusIO`.

### Logical operation locks

Locks that serialize a logical user operation rather than physical Modbus I/O
(for example the per-entry DHW single-heatup lock in `integration/services.py`)
are not covered by this rule and remain allowed.
