"""Entry point used by the Android app (called from AzanService.java through Chaquopy)."""
import os
import time


def run(data_dir, tz_id=""):
    os.environ["IMOU_AZAN_DATA"] = data_dir
    if tz_id:
        os.environ["TZ"] = tz_id
        try:
            time.tzset()
        except AttributeError:
            pass
    from .__main__ import main
    main(["serve", "--host", "0.0.0.0", "--port", "8080"])
