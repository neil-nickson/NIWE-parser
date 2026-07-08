import unittest

import pandas as pd

from main import detect_height_from_column, infer_sensor_columns


class PipelineTests(unittest.TestCase):
    def test_sensor_detection_for_common_columns(self):
        df = pd.DataFrame(
            columns=[
                "100N;wind_speed;Avg",
                "80S;wind_speed;Max",
                "98N;wind_direction;Avg",
                "Temperature 2;temperature;Avg",
                "Battery;voltage;Avg",
                "Temperature 2;humidity;Avg",
                "barometric pressure;air_pressure;Avg",
            ]
        )

        sensor_columns = infer_sensor_columns(df)

        self.assertIn("100N;wind_speed;Avg", sensor_columns["wind_speed"])
        self.assertIn("98N;wind_direction;Avg", sensor_columns["wind_direction"])
        self.assertIn("Temperature 2;temperature;Avg", sensor_columns["temperature"])
        self.assertIn("Battery;voltage;Avg", sensor_columns["battery"])
        self.assertIn("Temperature 2;humidity;Avg", sensor_columns["humidity"])
        self.assertIn("barometric pressure;air_pressure;Avg", sensor_columns["pressure"])

    def test_height_detection_for_supported_labels(self):
        self.assertEqual(detect_height_from_column("100N;wind_speed;Avg"), 100)
        self.assertEqual(detect_height_from_column("80S;wind_speed;Avg"), 80)
        self.assertEqual(detect_height_from_column("50s;wind_speed;Avg"), 50)
        self.assertEqual(detect_height_from_column("10m;wind_speed;Avg"), 10)


if __name__ == "__main__":
    unittest.main()
