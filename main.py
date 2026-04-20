import atexit
import logging
import os
from ldclient import Context
from ldclient.client import LDClient
from ldclient.config import Config
from threading import Event
from halo import Halo


# Set sdk_key to your LaunchDarkly SDK key.
sdk_key = os.getenv('LAUNCHDARKLY_SDK_KEY')

# Set feature_flag_key to the feature flag key you want to evaluate.
feature_flag_key = os.getenv('LAUNCHDARKLY_FLAG_KEY', 'sample-feature')

# Set this environment variable to skip the loop process and evaluate the flag
# a single time.
ci = os.getenv('CI')


def show_evaluation_result(key: str, value: bool):
    print()
    print(f"*** The {key} feature flag evaluates to {value}")

    if value:
        show_banner()


def show_banner():
    print()
    print("        ██       ")
    print("          ██     ")
    print("      ████████   ")
    print("         ███████ ")
    print("██ LAUNCHDARKLY █")
    print("         ███████ ")
    print("      ████████   ")
    print("          ██     ")
    print("        ██       ")
    print()


class FlagValueChangeListener:
    def flag_value_change_listener(self, flag_change):
        show_evaluation_result(flag_change.key, flag_change.new_value)


if __name__ == "__main__":
    if not sdk_key:
        print("*** Please set the LAUNCHDARKLY_SDK_KEY env first")
        exit()
    if not feature_flag_key:
        print("*** Please set the LAUNCHDARKLY_FLAG_KEY env first")
        exit()

    logging.basicConfig(level=logging.DEBUG)

    # start_wait is an LDClient parameter, not a Config parameter.
    # The SDK continues connecting in the background even if the 5-second
    # timeout is exceeded; flag evaluations return fallback values until
    # initialization completes.
    config = Config(
        sdk_key,
        stream_uri="https://stream.launchdarkly.com",
        base_uri="https://sdk.launchdarkly.com",
        events_uri="https://events.launchdarkly.com",
        application={"id": "hello-python", "version": "1.0.0"}
    )
    client = LDClient(config, start_wait=5)

    atexit.register(client.close)

    if not client.is_initialized():
        print("*** SDK failed to initialize within the timeout. Continuing with fallback values.")
        print("*** Check your internet connection and SDK key.")
    else:
        print("*** SDK successfully initialized")

    # Set up the evaluation context. This context should appear on your
    # LaunchDarkly contexts dashboard soon after you run the demo.
    # Multi-context captures both the individual user and their organization so
    # targeting rules can apply to either dimension independently.
    context = Context.create_multi(
        Context.builder('example-user-key')
            .kind('user')
            .name('Sandy')
            # Mark name as private so it is not sent to LaunchDarkly events.
            .private('name')
            .build(),
        Context.builder('org-key-123')
            .kind('organization')
            .name('Acme Inc.')
            .build()
    )

    # Fallback value False = fail closed. If the SDK is unavailable the feature
    # remains off, which is the safe default for an unreleased feature.
    flag_value = client.variation(feature_flag_key, context, False)
    show_evaluation_result(feature_flag_key, flag_value)

    if ci is None:
        change_listener = FlagValueChangeListener()
        listener = client.flag_tracker \
            .add_flag_value_change_listener(feature_flag_key, context, change_listener.flag_value_change_listener)

        with Halo(text='Waiting for changes', spinner='dots'):
            try:
                Event().wait()
            except KeyboardInterrupt:
                pass
            finally:
                # Unregister the change listener before exiting.
                client.flag_tracker.remove_listener(listener)
