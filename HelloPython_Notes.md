# 

This document describes the LaunchDarkly-specific changes applied on top of the [official hello-python sample](https://github.com/launchdarkly/hello-python). Each section explains **what** was changed and **why** it matters.

## Summary of Changes

| Area | Original | Updated |
| :---- | :---- | :---- |
| Client creation | `ldclient.set_config` / `ldclient.get()` singleton | `LDClient(config, start_wait=5)` direct instantiation |
| SDK config | `Config(sdk_key)` defaults only | Explicit endpoints \+ `application` metadata |
| Startup timeout | Default 5 s (implicit) | 5 seconds (explicit), then continue with fallback values |
| Init failure | `exit()` | Log warning, continue (fail-open) |
| Logging | None | `logging.basicConfig(level=logging.DEBUG)` |
| Shutdown | None | `atexit.register(client.close)` |
| Context | Single `user` context | Multi-context: `user` \+ `organization` |
| PII protection | None | `name` marked as private on `user` context |
| Listener cleanup | Never removed | `remove_listener` called in `finally` block |

## 1\. Direct `LDClient` Instantiation (instead of the global singleton)

**Original**

```py
ldclient.set_config(Config(sdk_key))
# accessed later via ldclient.get()
```

**Updated**

```py
from ldclient.client import LDClient

client = LDClient(config, start_wait=5)
```

The original sample uses the module-level singleton (`ldclient.set_config` / `ldclient.get()`). The updated version instantiates `LDClient` directly, which:

- Makes the client an ordinary Python object with a clear lifetime.  
- Allows `start_wait` to be passed as a constructor argument, giving the SDK 5 seconds to connect before continuing with fallback values.

**Use the singleton pattern(Always)**

 If your application only needs a single `LDClient` for the entire process, the original `set_config` / `get()` approach is ideal. It ensures one shared instance across all modules without passing the client around, and `ldclient.get()` internally creates the `LDClient` with the same default 5-second `start_wait`. Choose direct instantiation only when you need multiple client instances, a custom `start_wait`, or explicit control over the client lifecycle (e.g., `atexit` registration, forked processes).

## 2\. Advanced `Config` Options

**Original**

```py
ldclient.set_config(Config(sdk_key))
```

**Updated**

```py
config = Config(
    sdk_key,
    stream_uri="https://stream.launchdarkly.com",
    base_uri="https://sdk.launchdarkly.com",
    events_uri="https://events.launchdarkly.com",
    application={"id": "hello-python", "version": "1.0.0"}
)
```

### What changed and why

| Setting | Purpose |
| :---- | :---- |
| `stream_uri` / `base_uri` / `events_uri` | Makes service endpoints explicit. Required when routing through a [Relay Proxy](https://docs.launchdarkly.com/sdk/relay-proxy) or a private network endpoint; harmless when pointing at the default LD URLs. |
| `application` | Sends application metadata (ID and version)  |

## 3\. Explicit Startup Timeout (`start_wait`)

**Original**: uses the default 5-second `start_wait` **implicitly** (via the internal `LDClient` created by `ldclient.set_config`), then exits on failure.

**Updated**

```py
client = LDClient(config, start_wait=5)
```

`start_wait=5` (seconds) caps how long the constructor blocks. The Python SDK's default is already 5 seconds, so this line makes the existing default **explicit**. This is important for readability and so the timeout is visible to anyone reviewing the code. If the SDK has not connected within the timeout, `LDClient` returns and `client.is_initialized()` is `False`. Combined with the fail-open pattern in Section 6, the application continues serving the fallback value (`False`) while the SDK retries in the background.

## 4\. Debug-Level Logging

**Original**:  no logging configuration.

**Updated**

```py
import logging
logging.basicConfig(level=logging.DEBUG)
```

Python's standard `logging` module is used at `DEBUG` level, which causes the LaunchDarkly SDK to emit verbose output including flag evaluations, streaming reconnects, and event flushes. Change to `logging.WARNING` in production to suppress routine SDK chatter.

## 5\. Graceful Shutdown with `atexit`

**Original**: no shutdown handler; in-flight analytics events could be dropped.

**Updated**

```py
import atexit
atexit.register(client.close)
```

`client.close()` flushes all pending analytics events and closes the streaming connection cleanly. Registering it with `atexit` ensures it runs on any normal interpreter exit (including unhandled exceptions), not just on `KeyboardInterrupt`.

## 6\. Resilient Initialization (Fail-Open)

**Original**: calls `exit()` if the SDK does not connect.

```py
if not ldclient.get().is_initialized():
    print("*** SDK failed to initialize. ...")
    exit()
```

**Updated**:  logs a warning and continues with fallback values.

```py
if not client.is_initialized():
    print("*** SDK failed to initialize within the timeout. Continuing with fallback values.")
    print("*** Check your internet connection and SDK key.")
else:
    print("*** SDK successfully initialized")
```

This **fail-open** pattern keeps the application running even when LaunchDarkly is temporarily unreachable, which is the correct behavior for any feature that has a safe default. The SDK reconnects automatically once the network is available.

## 7\. Multi-Context Evaluation

**Original**: single `user` context.

```py
context = Context.builder('example-user-key').kind('user').name('Sandy').build()
```

**Updated**: multi-context combining a `user` and an `organization` context.

```py
context = Context.create_multi(
    Context.builder('example-user-key')
        .kind('user')
        .name('Sandy')
        .private('name')   # ← PII kept out of LaunchDarkly events
        .build(),
    Context.builder('org-key-123')
        .kind('organization')
        .name('Acme Inc.')
        .build()
)
```

### Why multi-context?

Multi-context lets you write targeting rules against **any combination of context kinds** in a single flag evaluation:

- Target by **individual user** attributes (role, plan tier, beta opt-in …)  
- Target by **organization** attributes (industry, contract tier, region …)  
- Target when *both* conditions are true simultaneously

This is the recommended approach for B2B SaaS products where a single action involves both an end-user identity and an organizational identity.

### Private attribute: `name`

`.private('name')` marks the `name` attribute as private for the `user` context. The SDK still uses the value when evaluating rules locally, but it is **redacted from event payloads** sent to LaunchDarkly, protecting PII in your analytics data.

See: [Private context attributes](https://docs.launchdarkly.com/home/contexts/attributes#private-context-attributes)

## 8\. Flag Change Listener Cleanup

**Original**: the listener is registered but never removed.

**Updated**

```py
try:
    Event().wait()
except KeyboardInterrupt:
    pass
finally:
    # Unregister the change listener before exiting.
    client.flag_tracker.remove_listener(listener)
```

Calling `remove_listener` in the `finally` block ensures the callback is deregistered before `client.close()` runs, avoiding any potential race condition where an in-flight flag-change notification tries to invoke a callback after the client has shut down.

