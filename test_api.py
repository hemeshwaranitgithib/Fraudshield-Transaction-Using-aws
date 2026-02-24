import urllib.request, json

payload = json.dumps({
    "transaction": {
        "amount": 45000,
        "merchant": "CryptoExchange Pro",
        "hour": 2,
        "velocity_3h": 15,
        "country_mismatch": 1,
        "merchant_risk_score": 0.92,
        "card_age_days": 3,
        "is_new_device": 1,
        "distance_from_home_km": 1500,
        "category": "Crypto",
        "location": "Overseas"
    }
}).encode()

req = urllib.request.Request(
    "http://localhost:5000/api/analyze",
    data=payload,
    headers={"Content-Type": "application/json"},
    method="POST"
)
resp = json.loads(urllib.request.urlopen(req).read())
v = resp["final_verdict"]
ml = resp["ml_result"]
rule = resp["rule_result"]
print("=== FRAUD ANALYSIS RESULT ===")
print("Transaction ID  :", resp["transaction_id"])
print("VERDICT         :", v["verdict"])
print("Combined Score  :", round(v["combined_score"] * 100, 1), "%")
print("ML Ensemble     :", round(ml["ensemble_score"] * 100, 1), "%")
print("Rule Risk Score :", round(rule["rule_risk_score"] * 100, 1), "%")
print("Rules Triggered :", len(rule["rules_triggered"]))
print("Lambda Duration :", resp["lambda_duration_ms"], "ms")
print()
for r in rule["rules_triggered"]:
    print(" [" + r["severity"] + "]", r["rule"], "->", r["detail"])
print()
print("GENAI EXPLANATION:")
print(resp["explanation"][:500])
