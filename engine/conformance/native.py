"""Line-oriented adapter for an installed benefitpredict-native wheel."""
import sys
import benefitpredict_native

for line in sys.stdin:
    print(benefitpredict_native.execute_json(line), flush=True)
