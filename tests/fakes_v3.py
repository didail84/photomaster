"""Moteurs simulés pour les tests V3 (Whisper, LLM, météo)."""


class FakeWhisper:
    def transcribe(self, path):
        return "Fuite constatée sur la bâche angle nord, prévoir reprise des soudures"


class FakeLLM:
    def complete(self, prompt):
        assert "N'invente AUCUN fait" in prompt
        return "Compte rendu rédigé (simulation) :\n" + prompt.split("\n\n", 1)[1][:200]


def fake_weather(url):
    import urllib.parse as up
    q = dict(up.parse_qsl(up.urlparse(url).query))
    from datetime import date, timedelta
    d0, d1 = date.fromisoformat(q["start_date"]), date.fromisoformat(q["end_date"])
    days = [(d0 + timedelta(days=i)).isoformat() for i in range((d1 - d0).days + 1)]
    rain = [14.0 if d.endswith("-05") else 0.0 for d in days]
    return {"daily": {"time": days, "weather_code": [63 if r else 1 for r in rain],
                      "temperature_2m_max": [24.0] * len(days), "temperature_2m_min": [12.0] * len(days),
                      "precipitation_sum": rain, "rain_sum": rain, "snowfall_sum": [0.0] * len(days),
                      "wind_speed_10m_max": [20.0] * len(days), "wind_gusts_10m_max": [35.0] * len(days),
                      "precipitation_hours": [5 if r else 0 for r in rain]}}
