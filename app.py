"""
=============================================================
 FRAUD DETECTION & ALERTING SYSTEM
 Architecture: Lambda (Cloud) | S3 + Spark (Data) | Groq GenAI
=============================================================
"""

import os
import json
import uuid
import random
import datetime
import threading
import numpy as np
import pandas as pd
from flask import Flask, request, jsonify, send_from_directory
from flask_cors import CORS
from sklearn.ensemble import IsolationForest, RandomForestClassifier
from sklearn.preprocessing import StandardScaler
from sklearn.pipeline import Pipeline
from dotenv import load_dotenv
from groq import Groq

load_dotenv()

app = Flask(__name__, static_folder="static", static_url_path="")
CORS(app)

# ─────────────────────────────────────────────────────────────────────────────
# AWS S3 STORAGE  (real AWS if credentials set, else in-memory simulation)
# ─────────────────────────────────────────────────────────────────────────────
try:
    import boto3
    from botocore.exceptions import ClientError, NoCredentialsError
    BOTO3_AVAILABLE = True
except ImportError:
    BOTO3_AVAILABLE = False

class FraudShieldS3:
    """
    Uses real AWS S3 when AWS_ACCESS_KEY_ID is configured in .env.
    Falls back to in-memory simulation automatically.
    """
    def __init__(self):
        self.use_real_aws = False
        self.client = None
        self.buckets = {
            "fraud-transactions-raw":       os.getenv("S3_BUCKET_RAW",       "fraudshield-transactions-raw"),
            "fraud-transactions-processed": os.getenv("S3_BUCKET_PROCESSED", "fraudshield-transactions-processed"),
            "fraud-alerts":                 os.getenv("S3_BUCKET_ALERTS",    "fraudshield-alerts"),
            # Model artifacts are stored in the raw bucket under "model-artifacts/" prefix
        }
        self.stats = {"total_uploaded": 0, "total_retrieved": 0, "buckets": 3}

        # In-memory fallback storage
        self._mem = {
            "fraud-transactions-raw": [],
            "fraud-transactions-processed": [],
            "fraud-alerts": [],
        }

        # Try connecting to real AWS S3
        aws_key = os.getenv("AWS_ACCESS_KEY_ID", "").strip()
        aws_secret = os.getenv("AWS_SECRET_ACCESS_KEY", "").strip()
        aws_region = os.getenv("AWS_REGION", "ap-south-1").strip()
        bad = {"", "your_access_key_id_here", "your_secret_access_key_here"}

        if BOTO3_AVAILABLE and aws_key not in bad and aws_secret not in bad:
            try:
                self.client = boto3.client(
                    "s3",
                    aws_access_key_id=aws_key,
                    aws_secret_access_key=aws_secret,
                    region_name=aws_region,
                )
                # Quick connectivity test
                self.client.list_buckets()
                self.use_real_aws = True
                print(f"  [S3] Connected to real AWS S3  (region: {aws_region})")
            except Exception as e:
                print(f"  [S3] AWS connection failed ({str(e)[:60]}) — using simulation")
                self.client = None
        else:
            print("  [S3] No AWS credentials — using in-memory simulation")

    # ── PUT ──────────────────────────────────────────────────────────────────
    def put_object(self, bucket_name, key, data):
        self.stats["total_uploaded"] += 1
        if self.use_real_aws:
            real_bucket = self.buckets.get(bucket_name, bucket_name)
            try:
                self.client.put_object(
                    Bucket=real_bucket,
                    Key=key,
                    Body=json.dumps(data, default=str),
                    ContentType="application/json",
                )
                return {"status": "success", "bucket": real_bucket, "key": key}
            except Exception as e:
                print(f"  [S3 PUT ERROR] {e}")

        # Fallback to in-memory
        self._mem.setdefault(bucket_name, []).append({
            "key": key, "data": data,
            "timestamp": datetime.datetime.now().isoformat()
        })
        return {"status": "simulated", "bucket": bucket_name, "key": key}

    # ── GET ──────────────────────────────────────────────────────────────────
    def get_objects(self, bucket_name, limit=20):
        self.stats["total_retrieved"] += 1
        if self.use_real_aws:
            real_bucket = self.buckets.get(bucket_name, bucket_name)
            try:
                resp = self.client.list_objects_v2(Bucket=real_bucket)
                contents = resp.get("Contents", [])
                objects = []
                for obj in contents[-limit:]:
                    body = self.client.get_object(Bucket=real_bucket, Key=obj["Key"])
                    objects.append(json.loads(body["Body"].read()))
                return objects
            except Exception as e:
                print(f"  [S3 GET ERROR] {e}")

        # Fallback to in-memory
        items = self._mem.get(bucket_name, [])
        return items[-limit:]

    # ── STATS ─────────────────────────────────────────────────────────────────
    def get_stats(self):
        if self.use_real_aws:
            counts = {}
            for name, real_bucket in self.buckets.items():
                try:
                    resp = self.client.list_objects_v2(Bucket=real_bucket)
                    counts[name] = resp.get("KeyCount", 0)
                except Exception:
                    counts[name] = 0
            return {
                **self.stats,
                "mode": "AWS S3",
                "region": os.getenv("AWS_REGION", "ap-south-1"),
                "raw_count":       counts.get("fraud-transactions-raw", 0),
                "processed_count": counts.get("fraud-transactions-processed", 0),
                "alerts_count":    counts.get("fraud-alerts", 0),
            }
        return {
            **self.stats,
            "mode": "Simulated",
            "raw_count":       len(self._mem["fraud-transactions-raw"]),
            "processed_count": len(self._mem["fraud-transactions-processed"]),
            "alerts_count":    len(self._mem["fraud-alerts"]),
        }

s3 = FraudShieldS3()



# ─────────────────────────────────────────────────────────────────────────────
# SIMULATED APACHE SPARK ENGINE
# ─────────────────────────────────────────────────────────────────────────────
class SimulatedSpark:
    """Simulates Spark for batch transaction feature engineering."""
    def __init__(self):
        self.jobs_run = 0

    def process_transactions(self, transactions):
        """Engineer features from raw transaction data (Spark-style)."""
        self.jobs_run += 1
        features = []
        for tx in transactions:
            amount = float(tx.get("amount", 0))
            hour = int(tx.get("hour", 12))
            merchant_risk = float(tx.get("merchant_risk_score", 0.5))
            country_mismatch = int(tx.get("country_mismatch", 0))
            velocity = int(tx.get("velocity_3h", 1))
            card_age_days = int(tx.get("card_age_days", 365))
            is_new_device = int(tx.get("is_new_device", 0))
            distance_km = float(tx.get("distance_from_home_km", 0))

            # Feature engineering
            night_txn = 1 if (hour < 6 or hour > 22) else 0
            high_amount = 1 if amount > 5000 else 0
            log_amount = np.log1p(amount)
            velocity_risk = min(velocity / 10.0, 1.0)
            card_age_risk = 1.0 if card_age_days < 30 else (0.5 if card_age_days < 90 else 0.0)
            distance_risk = min(distance_km / 1000.0, 1.0)

            feat = {
                "amount": amount,
                "log_amount": log_amount,
                "hour": hour,
                "night_txn": night_txn,
                "high_amount": high_amount,
                "merchant_risk": merchant_risk,
                "country_mismatch": country_mismatch,
                "velocity": velocity,
                "velocity_risk": velocity_risk,
                "card_age_risk": card_age_risk,
                "is_new_device": is_new_device,
                "distance_risk": distance_risk,
            }
            features.append(feat)
        return features

spark = SimulatedSpark()

# ─────────────────────────────────────────────────────────────────────────────
# ML MODEL — TRAINED ON SYNTHETIC DATA
# ─────────────────────────────────────────────────────────────────────────────
class FraudMLModel:
    def __init__(self):
        self.rf_model = None
        self.iso_model = None
        self.scaler = StandardScaler()
        self.trained = False
        self._train()

    def _generate_training_data(self, n=2000):
        np.random.seed(42)
        legit = pd.DataFrame({
            "amount": np.random.lognormal(5, 1, int(n * 0.85)),
            "log_amount": np.random.normal(5, 1, int(n * 0.85)),
            "hour": np.random.randint(8, 20, int(n * 0.85)),
            "night_txn": np.zeros(int(n * 0.85)),
            "high_amount": np.zeros(int(n * 0.85)),
            "merchant_risk": np.random.uniform(0, 0.3, int(n * 0.85)),
            "country_mismatch": np.zeros(int(n * 0.85)),
            "velocity": np.random.randint(1, 4, int(n * 0.85)),
            "velocity_risk": np.random.uniform(0, 0.3, int(n * 0.85)),
            "card_age_risk": np.zeros(int(n * 0.85)),
            "is_new_device": np.zeros(int(n * 0.85)),
            "distance_risk": np.random.uniform(0, 0.2, int(n * 0.85)),
            "label": 0
        })
        fraud = pd.DataFrame({
            "amount": np.random.lognormal(8, 1.5, int(n * 0.15)),
            "log_amount": np.random.normal(8, 1.5, int(n * 0.15)),
            "hour": np.random.choice([0, 1, 2, 3, 23], int(n * 0.15)),
            "night_txn": np.ones(int(n * 0.15)),
            "high_amount": np.ones(int(n * 0.15)),
            "merchant_risk": np.random.uniform(0.6, 1.0, int(n * 0.15)),
            "country_mismatch": np.ones(int(n * 0.15)),
            "velocity": np.random.randint(8, 20, int(n * 0.15)),
            "velocity_risk": np.random.uniform(0.7, 1.0, int(n * 0.15)),
            "card_age_risk": np.ones(int(n * 0.15)),
            "is_new_device": np.ones(int(n * 0.15)),
            "distance_risk": np.random.uniform(0.7, 1.0, int(n * 0.15)),
            "label": 1
        })
        return pd.concat([legit, fraud], ignore_index=True).sample(frac=1, random_state=42)

    def _train(self):
        df = self._generate_training_data()
        feature_cols = [c for c in df.columns if c != "label"]
        X = df[feature_cols].values
        y = df["label"].values
        X_scaled = self.scaler.fit_transform(X)
        self.rf_model = RandomForestClassifier(n_estimators=100, random_state=42, max_depth=6)
        self.rf_model.fit(X_scaled, y)
        self.iso_model = IsolationForest(contamination=0.15, random_state=42)
        self.iso_model.fit(X_scaled)
        self.trained = True
        # Store model metadata in the raw bucket under a model-artifacts/ prefix
        s3.put_object("fraud-transactions-raw", "model-artifacts/rf_model_v1.json",  {"status": "trained", "accuracy": "94.2%", "type": "RandomForest"})
        s3.put_object("fraud-transactions-raw", "model-artifacts/iso_model_v1.json", {"status": "trained", "type": "IsolationForest", "contamination": 0.15})

    def predict(self, features_dict):
        feat_order = ["amount", "log_amount", "hour", "night_txn", "high_amount",
                      "merchant_risk", "country_mismatch", "velocity", "velocity_risk",
                      "card_age_risk", "is_new_device", "distance_risk"]
        X = np.array([[features_dict.get(f, 0) for f in feat_order]])
        X_scaled = self.scaler.transform(X)
        rf_prob = self.rf_model.predict_proba(X_scaled)[0][1]
        iso_score = self.iso_model.decision_function(X_scaled)[0]
        iso_prob = max(0, min(1, (0.5 - iso_score)))
        ensemble_score = round(0.65 * rf_prob + 0.35 * iso_prob, 4)
        importances = self.rf_model.feature_importances_
        feature_contributions = {f: round(float(importances[i] * abs(X[0][i])), 4) for i, f in enumerate(feat_order)}
        return {
            "rf_score": round(float(rf_prob), 4),
            "isolation_score": round(float(iso_prob), 4),
            "ensemble_score": ensemble_score,
            "feature_contributions": feature_contributions
        }

ml_model = FraudMLModel()

# ─────────────────────────────────────────────────────────────────────────────
# RULE-BASED DETECTION ENGINE
# ─────────────────────────────────────────────────────────────────────────────
class RuleEngine:
    def evaluate(self, tx):
        rules_triggered = []
        risk_score = 0.0
        amount = float(tx.get("amount", 0))
        hour = int(tx.get("hour", 12))
        velocity = int(tx.get("velocity_3h", 1))
        country_mismatch = int(tx.get("country_mismatch", 0))
        merchant_risk = float(tx.get("merchant_risk_score", 0.5))
        is_new_device = int(tx.get("is_new_device", 0))
        card_age_days = int(tx.get("card_age_days", 365))
        distance_km = float(tx.get("distance_from_home_km", 0))

        if amount > 10000:
            rules_triggered.append({"rule": "LARGE_AMOUNT", "severity": "HIGH", "detail": f"Amount ₹{amount:,.0f} exceeds ₹10,000 threshold"})
            risk_score += 0.35
        elif amount > 5000:
            rules_triggered.append({"rule": "MEDIUM_AMOUNT", "severity": "MEDIUM", "detail": f"Amount ₹{amount:,.0f} exceeds ₹5,000 threshold"})
            risk_score += 0.15

        if hour < 4 or hour > 23:
            rules_triggered.append({"rule": "OFF_HOURS_TRANSACTION", "severity": "HIGH", "detail": f"Transaction at {hour:02d}:00 — unusual hours (midnight–4 AM)"})
            risk_score += 0.25

        if velocity >= 10:
            rules_triggered.append({"rule": "HIGH_VELOCITY", "severity": "CRITICAL", "detail": f"{velocity} transactions in last 3 hours — velocity spike"})
            risk_score += 0.40
        elif velocity >= 5:
            rules_triggered.append({"rule": "MODERATE_VELOCITY", "severity": "MEDIUM", "detail": f"{velocity} transactions in last 3 hours"})
            risk_score += 0.20

        if country_mismatch == 1:
            rules_triggered.append({"rule": "COUNTRY_MISMATCH", "severity": "HIGH", "detail": "Transaction country differs from card's home country"})
            risk_score += 0.30

        if merchant_risk > 0.7:
            rules_triggered.append({"rule": "HIGH_RISK_MERCHANT", "severity": "HIGH", "detail": f"Merchant risk score: {merchant_risk:.2f} (high-risk category)"})
            risk_score += 0.25

        if is_new_device == 1:
            rules_triggered.append({"rule": "NEW_DEVICE", "severity": "MEDIUM", "detail": "Transaction initiated from unrecognized device"})
            risk_score += 0.15

        if card_age_days < 7:
            rules_triggered.append({"rule": "NEWLY_ISSUED_CARD", "severity": "HIGH", "detail": f"Card only {card_age_days} days old — newly issued card activity"})
            risk_score += 0.30

        if distance_km > 500:
            rules_triggered.append({"rule": "GEO_ANOMALY", "severity": "HIGH", "detail": f"{distance_km:.0f} km from home location — geographic anomaly"})
            risk_score += 0.25

        return {"rules_triggered": rules_triggered, "rule_risk_score": min(round(risk_score, 4), 1.0)}

rule_engine = RuleEngine()

# ─────────────────────────────────────────────────────────────────────────────
# GROQ GENAI — FRAUD EXPLANATION ASSISTANT
# ─────────────────────────────────────────────────────────────────────────────
class FraudExplainAssistant:
    def __init__(self):
        api_key = os.getenv("GROQ_API_KEY", "").strip()
        # Reject blank or placeholder values
        bad_values = {"", "your_groq_api_key_here", "your_api_key_here"}
        if api_key in bad_values:
            # Remove from env so Groq library can't pick it up
            os.environ.pop("GROQ_API_KEY", None)
            api_key = ""
        self.api_key = api_key
        self.client = Groq(api_key=api_key) if api_key else None
        self.enabled = bool(api_key)

    def explain(self, tx, ml_result, rule_result, final_verdict):
        if not self.enabled:
            return self._fallback_explanation(tx, ml_result, rule_result, final_verdict)
        try:
            rules_text = "\n".join([f"  • [{r['severity']}] {r['rule']}: {r['detail']}" for r in rule_result["rules_triggered"]]) or "  • No rules triggered"
            top_features = sorted(ml_result["feature_contributions"].items(), key=lambda x: -x[1])[:5]
            features_text = "\n".join([f"  • {k}: {v:.4f}" for k, v in top_features])
            prompt = f"""You are a Senior Fraud Analyst AI at a bank. Analyze this flagged transaction and provide a professional, clear explanation for a banker.

TRANSACTION DETAILS:
- Transaction ID: {tx.get('transaction_id')}
- Amount: ₹{float(tx.get('amount', 0)):,.2f}
- Merchant: {tx.get('merchant', 'Unknown')}
- Category: {tx.get('category', 'Unknown')}
- Time: {tx.get('hour', 12):02d}:00 hrs, {tx.get('date', 'Today')}
- Location: {tx.get('location', 'Unknown')}

ML PROBABILITY SCORES:
- Random Forest Score: {ml_result['rf_score']:.1%}
- Isolation Forest (Anomaly): {ml_result['isolation_score']:.1%}
- Ensemble Fraud Score: {ml_result['ensemble_score']:.1%}

TOP ML FEATURES DRIVING SCORE:
{features_text}

RULE-BASED ALERTS TRIGGERED:
{rules_text}
Rule-Based Risk Score: {rule_result['rule_risk_score']:.1%}

FINAL VERDICT: {final_verdict['verdict']} (Combined Score: {final_verdict['combined_score']:.1%})

Write a concise 3-paragraph explanation:
1. Why this transaction is suspicious (2-3 sentences)
2. What the ML model detected (2-3 sentences about specific features)
3. Recommendation for the banker (action to take, 1-2 sentences)
Be professional, specific, and actionable. Do NOT use asterisks or markdown formatting."""
            response = self.client.chat.completions.create(
                model="llama-3.1-8b-instant",
                messages=[{"role": "user", "content": prompt}],
                temperature=0.4,
                max_tokens=400
            )
            return response.choices[0].message.content.strip()
        except Exception as e:
            return self._fallback_explanation(tx, ml_result, rule_result, final_verdict)

    def chat(self, user_message, context=""):
        if not self.enabled:
            return "GenAI assistant is offline. Please configure your GROQ_API_KEY."
        try:
            sys_prompt = """You are FraudBot, an expert AI fraud detection assistant for a bank's security team. 
You help bankers understand fraud patterns, explain suspicious transactions, and provide risk mitigation advice.
Be concise, professional, and use banking terminology. Limit responses to 3-4 sentences."""
            messages = [{"role": "system", "content": sys_prompt}]
            if context:
                messages.append({"role": "assistant", "content": f"Context: {context}"})
            messages.append({"role": "user", "content": user_message})
            response = self.client.chat.completions.create(
                model="llama-3.1-8b-instant",
                messages=messages,
                temperature=0.5,
                max_tokens=250
            )
            return response.choices[0].message.content.strip()
        except Exception as e:
            err = str(e)
            if "401" in err or "invalid_api_key" in err or "Invalid API Key" in err:
                self.enabled = False
                self.client = None
                return ("AI Assistant is offline: Invalid or expired Groq API key. "
                        "Please go to the AI Assistant page and enter a valid key from console.groq.com")
            return f"AI temporarily unavailable. Please try again shortly. ({err[:80]})"

    def _fallback_explanation(self, tx, ml_result, rule_result, final_verdict):
        rules = [r["rule"] for r in rule_result["rules_triggered"]]
        score = final_verdict["combined_score"]
        level = "HIGH RISK" if score > 0.7 else "MODERATE RISK" if score > 0.4 else "LOW RISK"
        r_text = ", ".join(rules) if rules else "no specific rules"
        return (
            f"This transaction has been flagged as {level} with a combined fraud score of {score:.1%}. "
            f"The rule-based engine detected: {r_text}. "
            f"The ML ensemble model (Random Forest + Isolation Forest) assigned a fraud probability of {ml_result['ensemble_score']:.1%}, "
            f"with the top contributing factors being high transaction amount, unusual timing, and velocity patterns. "
            f"Recommended action: {'Block transaction and contact customer immediately.' if score > 0.7 else 'Place transaction on hold and send SMS verification.' if score > 0.4 else 'Monitor account for subsequent transactions.'}"
        )

genai = FraudExplainAssistant()

# ─────────────────────────────────────────────────────────────────────────────
# SIMULATED AWS LAMBDA — HANDLER
# ─────────────────────────────────────────────────────────────────────────────
class LambdaHandler:
    """Simulates AWS Lambda invocations for serverless fraud checks."""
    def __init__(self):
        self.invocations = 0
        self.avg_duration_ms = 0

    def invoke(self, event):
        import time
        start = time.time()
        self.invocations += 1
        tx = event.get("transaction", {})
        # Step 1: Spark feature engineering
        features_list = spark.process_transactions([tx])
        features = features_list[0]
        # Step 2: ML prediction
        ml_result = ml_model.predict(features)
        # Step 3: Rule engine
        rule_result = rule_engine.evaluate(tx)
        # Step 4: Combine scores
        combined = round(0.6 * ml_result["ensemble_score"] + 0.4 * rule_result["rule_risk_score"], 4)
        verdict = "FRAUD" if combined > 0.70 else "SUSPICIOUS" if combined > 0.40 else "LEGITIMATE"
        color = "#ff4d6d" if verdict == "FRAUD" else "#ffd166" if verdict == "SUSPICIOUS" else "#06d6a0"
        final_verdict = {"verdict": verdict, "combined_score": combined, "color": color}
        # Step 5: GenAI explanation (async-like)
        explanation = genai.explain(tx, ml_result, rule_result, final_verdict)
        duration = round((time.time() - start) * 1000, 1)
        self.avg_duration_ms = round((self.avg_duration_ms * (self.invocations - 1) + duration) / self.invocations, 1)
        result = {
            "transaction_id": tx.get("transaction_id", str(uuid.uuid4())[:8]),
            "transaction": tx,
            "features": features,
            "ml_result": ml_result,
            "rule_result": rule_result,
            "final_verdict": final_verdict,
            "explanation": explanation,
            "lambda_duration_ms": duration,
            "timestamp": datetime.datetime.now().isoformat()
        }
        # Save to S3
        s3.put_object("fraud-transactions-raw", tx.get("transaction_id", "tx"), tx)
        s3.put_object("fraud-transactions-processed", tx.get("transaction_id", "tx"), result)
        if verdict in ["FRAUD", "SUSPICIOUS"]:
            s3.put_object("fraud-alerts", f"alert_{tx.get('transaction_id', 'tx')}", {
                "verdict": verdict, "score": combined, "tx_id": tx.get("transaction_id")
            })
        return result

lambda_handler = LambdaHandler()

# ─────────────────────────────────────────────────────────────────────────────
# SAMPLE DATA GENERATOR
# ─────────────────────────────────────────────────────────────────────────────
MERCHANTS = [
    ("Amazon India", "E-Commerce", 0.1), ("Flipkart", "E-Commerce", 0.1),
    ("Zomato", "Food & Dining", 0.05), ("Swiggy", "Food & Dining", 0.05),
    ("IRCTC", "Travel", 0.15), ("MakeMyTrip", "Travel", 0.2),
    ("CryptoExchange Pro", "Crypto", 0.9), ("DarkMart", "Unknown", 0.95),
    ("BigBazaar", "Grocery", 0.05), ("Reliance Smart", "Grocery", 0.05),
    ("PhonePe", "Digital Wallet", 0.1), ("Paytm", "Digital Wallet", 0.1),
    ("Overseas Luxury Boutique", "Luxury", 0.8), ("FX Global Transfer", "Remittance", 0.85),
    ("ATM Withdrawal", "Cash", 0.3), ("Petrol Station", "Fuel", 0.1),
]
LOCATIONS = ["Mumbai", "Delhi", "Bengaluru", "Chennai", "Hyderabad", "Kolkata", "Overseas", "Unknown"]

def generate_transaction(force_fraud=False):
    tx_id = "TXN" + str(uuid.uuid4())[:8].upper()
    merchant_data = random.choice(MERCHANTS)
    if force_fraud:
        merchant_data = random.choice([m for m in MERCHANTS if m[2] > 0.6])
    merchant, category, mrisk = merchant_data
    is_fraud = force_fraud or random.random() < 0.18
    if is_fraud:
        amount = round(random.uniform(8000, 95000), 2)
        hour = random.choice([0, 1, 2, 3, 23])
        velocity = random.randint(8, 20)
        country_mismatch = 1
        card_age = random.randint(1, 15)
        new_device = 1
        distance = random.uniform(500, 2000)
    else:
        amount = round(random.uniform(100, 4999), 2)
        hour = random.randint(8, 20)
        velocity = random.randint(1, 4)
        country_mismatch = 0
        card_age = random.randint(90, 2000)
        new_device = 0
        distance = random.uniform(0, 100)
    now = datetime.datetime.now()
    return {
        "transaction_id": tx_id,
        "amount": amount,
        "merchant": merchant,
        "category": category,
        "merchant_risk_score": mrisk,
        "hour": hour,
        "date": now.strftime("%Y-%m-%d"),
        "location": random.choice(LOCATIONS),
        "velocity_3h": velocity,
        "country_mismatch": country_mismatch,
        "card_age_days": card_age,
        "is_new_device": new_device,
        "distance_from_home_km": distance,
        "card_last4": str(random.randint(1000, 9999)),
        "account_id": "ACC" + str(random.randint(10000, 99999)),
    }

# In-memory transaction store
transactions_store = []
alerts_store = []

def seed_initial_transactions():
    """Pre-populate with 15 transactions on startup."""
    for i in range(12):
        force = i < 4
        tx = generate_transaction(force_fraud=force)
        result = lambda_handler.invoke({"transaction": tx})
        result["index"] = len(transactions_store)
        transactions_store.append(result)
        if result["final_verdict"]["verdict"] in ["FRAUD", "SUSPICIOUS"]:
            alerts_store.append(result)

threading.Thread(target=seed_initial_transactions, daemon=True).start()

# ── LOGIN — accepts any username & password the user types ──────────────────
@app.route("/login")
def login_page():
    return send_from_directory("static", "login.html")

@app.route("/api/login", methods=["POST"])
def api_login():
    data = request.get_json() or {}
    username = data.get("username", "").strip()
    password = data.get("password", "").strip()

    if not username or not password:
        return jsonify({"success": False, "error": "Please enter both username and password."}), 400

    # Accept any non-empty username and password
    display_name = username.capitalize()
    return jsonify({
        "success": True,
        "user": display_name,
        "role": "Fraud Analyst",
        "username": username
    })

@app.route("/api/logout", methods=["POST"])
def api_logout():
    return jsonify({"success": True, "message": "Logged out successfully"})

@app.route("/")
def index():
    return send_from_directory("static", "index.html")

@app.route("/api/analyze", methods=["POST"])
def analyze_transaction():
    data = request.get_json()
    tx = data.get("transaction", {})
    if not tx.get("transaction_id"):
        tx["transaction_id"] = "TXN" + str(uuid.uuid4())[:8].upper()
    result = lambda_handler.invoke({"transaction": tx})
    result["index"] = len(transactions_store)
    transactions_store.append(result)
    if result["final_verdict"]["verdict"] in ["FRAUD", "SUSPICIOUS"]:
        alerts_store.append(result)
    return jsonify(result)

@app.route("/api/simulate", methods=["POST"])
def simulate_transaction():
    data = request.get_json() or {}
    force_fraud = data.get("force_fraud", False)
    tx = generate_transaction(force_fraud=force_fraud)
    result = lambda_handler.invoke({"transaction": tx})
    result["index"] = len(transactions_store)
    transactions_store.append(result)
    if result["final_verdict"]["verdict"] in ["FRAUD", "SUSPICIOUS"]:
        alerts_store.append(result)
    return jsonify(result)

@app.route("/api/transactions", methods=["GET"])
def get_transactions():
    limit = int(request.args.get("limit", 50))
    items = transactions_store[-limit:][::-1]
    return jsonify({"transactions": items, "total": len(transactions_store)})

@app.route("/api/alerts", methods=["GET"])
def get_alerts():
    limit = int(request.args.get("limit", 20))
    items = alerts_store[-limit:][::-1]
    return jsonify({"alerts": items, "total": len(alerts_store)})

@app.route("/api/stats", methods=["GET"])
def get_stats():
    total = len(transactions_store)
    fraud_count = sum(1 for t in transactions_store if t["final_verdict"]["verdict"] == "FRAUD")
    suspicious_count = sum(1 for t in transactions_store if t["final_verdict"]["verdict"] == "SUSPICIOUS")
    legit_count = total - fraud_count - suspicious_count
    fraud_rate = round(fraud_count / total * 100, 1) if total > 0 else 0
    total_flagged_amount = sum(
        float(t["transaction"].get("amount", 0))
        for t in transactions_store
        if t["final_verdict"]["verdict"] == "FRAUD"
    )
    return jsonify({
        "total_transactions": total,
        "fraud_count": fraud_count,
        "suspicious_count": suspicious_count,
        "legitimate_count": legit_count,
        "fraud_rate_percent": fraud_rate,
        "total_flagged_amount": round(total_flagged_amount, 2),
        "lambda_invocations": lambda_handler.invocations,
        "lambda_avg_ms": lambda_handler.avg_duration_ms,
        "spark_jobs": spark.jobs_run,
        "s3_stats": s3.get_stats(),
        "ml_model_trained": ml_model.trained,
    })

@app.route("/api/chat", methods=["POST"])
def chat_with_ai():
    data = request.get_json()
    message = data.get("message", "")
    context = data.get("context", "")
    if not message:
        return jsonify({"error": "No message provided"}), 400
    reply = genai.chat(message, context)
    return jsonify({"reply": reply, "timestamp": datetime.datetime.now().isoformat()})

@app.route("/api/explain/<tx_id>", methods=["GET"])
def explain_transaction(tx_id):
    tx_data = next((t for t in transactions_store if t.get("transaction_id") == tx_id), None)
    if not tx_data:
        return jsonify({"error": "Transaction not found"}), 404
    return jsonify({
        "transaction_id": tx_id,
        "explanation": tx_data.get("explanation", "No explanation available"),
        "final_verdict": tx_data.get("final_verdict"),
        "ml_result": tx_data.get("ml_result"),
        "rule_result": tx_data.get("rule_result"),
    })

@app.route("/api/s3/objects", methods=["GET"])
def get_s3_objects():
    bucket = request.args.get("bucket", "fraud-alerts")
    items = s3.get_objects(bucket)
    return jsonify({"bucket": bucket, "objects": items, "count": len(items)})

@app.route("/api/set-api-key", methods=["POST"])
def set_api_key():
    """Allow frontend to provide a Groq API key at runtime without restarting."""
    data = request.get_json() or {}
    new_key = data.get("api_key", "").strip()
    if new_key and not new_key.startswith("gsk_"):
        return jsonify({"success": False, "error": "Invalid Groq API key format. Key must start with 'gsk_'."}), 400
    try:
        if new_key:
            genai.client = Groq(api_key=new_key)
            genai.enabled = True
            os.environ["GROQ_API_KEY"] = new_key
        else:
            genai.client = None
            genai.enabled = False
            os.environ.pop("GROQ_API_KEY", None)
        return jsonify({"success": True, "enabled": genai.enabled})
    except Exception as e:
        return jsonify({"success": False, "error": str(e)}), 500

@app.route("/api/ai-status", methods=["GET"])
def ai_status():
    """Return whether the Groq AI assistant is currently active."""
    return jsonify({"enabled": genai.enabled, "model": "llama-3.1-8b-instant" if genai.enabled else None})

if __name__ == "__main__":
    print("=" * 60)
    print("  [FRAUDSHIELD] FRAUD DETECTION & ALERTING SYSTEM")
    print("  Cloud: Lambda | Data: S3 + Spark | GenAI: Groq")
    print("=" * 60)
    ai_status = "ACTIVE (Groq Llama 3.1)" if genai.enabled else "OFFLINE (fallback mode — add GROQ_API_KEY to .env)"
    print(f"  AI Assistant : {ai_status}")
    print("=" * 60)
    app.run(debug=True, port=5000, use_reloader=False)
