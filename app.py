from flask import Flask, render_template, request, jsonify
from flask_cors import CORS
from pymongo import MongoClient
import os
from dotenv import load_dotenv
import statistics
import threading
import time
import urllib.request

load_dotenv()

app = Flask(__name__)
CORS(app)

# --- CONFIGURATION MONGO DB ATLAS ---
MONGO_URI = os.environ.get("MONGO_URI")

client = MongoClient(MONGO_URI)
db = client['AgritechDB']
collection = db['recoltes']


# --- UTILITAIRES ---
def safe_stats(values):
    """Calcule les statistiques descriptives de manière sécurisée."""
    nums = [v for v in values if isinstance(v, (int, float))]
    if not nums:
        return {"min": 0, "max": 0, "moyenne": 0, "mediane": 0, "ecart_type": 0, "total": 0}
    return {
        "min": round(min(nums), 2),
        "max": round(max(nums), 2),
        "moyenne": round(statistics.mean(nums), 2),
        "mediane": round(statistics.median(nums), 2),
        "ecart_type": round(statistics.stdev(nums), 2) if len(nums) > 1 else 0,
        "total": round(sum(nums), 2)
    }


# --- ROUTES PRINCIPALES ---
@app.route('/')
def index():
    try:
        count = collection.count_documents({})
    except Exception:
        count = None
    return render_template('index.html', message=None, record_count=count)


@app.route('/submit', methods=['POST'])
def submit():
    try:
        data = {
            "region": request.form.get('region'),
            "culture": request.form.get('culture'),
            "sol": request.form.get('sol'),
            "superficie_ha": float(request.form.get('superficie', 0)),
            "pluviometrie_mm": float(request.form.get('pluviometrie', 0)),
            "engrais_kg": float(request.form.get('engrais', 0)),
            "temperature_c": float(request.form.get('temperature', 0)),
            "maladie": request.form.get('maladie'),
            "rendement_tonnes": float(request.form.get('rendement', 0))
        }

        # Validation côté serveur
        if not data["region"] or not data["culture"]:
            raise ValueError("Veuillez sélectionner une région et un type de culture.")
        if data["superficie_ha"] <= 0:
            raise ValueError("La superficie doit être supérieure à 0.")
        if data["rendement_tonnes"] < 0:
            raise ValueError("Le rendement ne peut pas être négatif.")

        collection.insert_one(data)
        count = collection.count_documents({})
        return render_template(
            'index.html',
            message="✅ Données enregistrées avec succès dans le Cloud Atlas !",
            record_count=count
        )
    except ValueError as ve:
        count = collection.count_documents({})
        return render_template(
            'index.html',
            message=f"⚠️ Erreur : {str(ve)}",
            record_count=count
        )
    except Exception as e:
        return render_template(
            'index.html',
            message=f"❌ Erreur serveur : {str(e)}",
            record_count=None
        )


# --- API REST : DONNÉES ---
@app.route('/api/data', methods=['GET'])
def get_data():
    """Retourne toutes les données de la collection."""
    try:
        docs = list(collection.find({}, {'_id': 0}))
        return jsonify({"success": True, "count": len(docs), "data": docs})
    except Exception as e:
        return jsonify({"success": False, "error": str(e)}), 500


@app.route('/api/count', methods=['GET'])
def get_count():
    """Retourne le nombre total de documents."""
    try:
        count = collection.count_documents({})
        return jsonify({"success": True, "count": count})
    except Exception as e:
        return jsonify({"success": False, "error": str(e)}), 500


# --- API REST : ANALYSE DESCRIPTIVE ---
@app.route('/api/analyse/stats', methods=['GET'])
def get_stats():
    """
    Statistiques descriptives globales :
    min, max, moyenne, médiane, écart-type pour chaque variable numérique.
    """
    try:
        docs = list(collection.find({}, {'_id': 0}))
        if not docs:
            return jsonify({"success": True, "count": 0, "stats": {}})

        champs_numeriques = {
            "superficie_ha": "Superficie (ha)",
            "pluviometrie_mm": "Pluviométrie (mm)",
            "engrais_kg": "Engrais (kg)",
            "temperature_c": "Température (°C)",
            "rendement_tonnes": "Rendement (tonnes)"
        }

        stats = {}
        for champ, label in champs_numeriques.items():
            valeurs = [doc.get(champ) for doc in docs if doc.get(champ) is not None]
            stats[champ] = {
                "label": label,
                **safe_stats(valeurs)
            }

        return jsonify({
            "success": True,
            "count": len(docs),
            "stats": stats
        })
    except Exception as e:
        return jsonify({"success": False, "error": str(e)}), 500


@app.route('/api/analyse/par-culture', methods=['GET'])
def analyse_par_culture():
    """
    Analyse descriptive groupée par type de culture.
    Rendement moyen, superficie totale, nombre d'entrées par culture.
    """
    try:
        docs = list(collection.find({}, {'_id': 0}))
        if not docs:
            return jsonify({"success": True, "data": []})

        groupes = {}
        for doc in docs:
            culture = doc.get('culture', 'Inconnu')
            if culture not in groupes:
                groupes[culture] = []
            groupes[culture].append(doc)

        result = []
        for culture, items in groupes.items():
            rendements = [d.get('rendement_tonnes', 0) for d in items]
            superficies = [d.get('superficie_ha', 0) for d in items]
            result.append({
                "culture": culture,
                "nombre": len(items),
                "rendement_moyen": round(statistics.mean(rendements), 2) if rendements else 0,
                "rendement_total": round(sum(rendements), 2),
                "superficie_totale": round(sum(superficies), 2),
                "rendement_min": round(min(rendements), 2) if rendements else 0,
                "rendement_max": round(max(rendements), 2) if rendements else 0,
            })

        result.sort(key=lambda x: x['rendement_moyen'], reverse=True)
        return jsonify({"success": True, "data": result})
    except Exception as e:
        return jsonify({"success": False, "error": str(e)}), 500


@app.route('/api/analyse/par-region', methods=['GET'])
def analyse_par_region():
    """
    Analyse descriptive groupée par région.
    """
    try:
        docs = list(collection.find({}, {'_id': 0}))
        if not docs:
            return jsonify({"success": True, "data": []})

        groupes = {}
        for doc in docs:
            region = doc.get('region', 'Inconnu')
            if region not in groupes:
                groupes[region] = []
            groupes[region].append(doc)

        result = []
        for region, items in groupes.items():
            rendements = [d.get('rendement_tonnes', 0) for d in items]
            cultures_uniques = list(set(d.get('culture') for d in items if d.get('culture')))
            result.append({
                "region": region,
                "nombre": len(items),
                "rendement_moyen": round(statistics.mean(rendements), 2) if rendements else 0,
                "rendement_total": round(sum(rendements), 2),
                "cultures": cultures_uniques,
                "nb_cultures": len(cultures_uniques)
            })

        result.sort(key=lambda x: x['rendement_moyen'], reverse=True)
        return jsonify({"success": True, "data": result})
    except Exception as e:
        return jsonify({"success": False, "error": str(e)}), 500


@app.route('/api/analyse/distribution', methods=['GET'])
def analyse_distribution():
    """
    Distribution des rendements par tranche pour visualisation.
    Répartition par maladie, type de sol.
    """
    try:
        docs = list(collection.find({}, {'_id': 0}))
        if not docs:
            return jsonify({"success": True, "data": {}})

        # Distribution par maladie
        maladies = {}
        for doc in docs:
            m = doc.get('maladie', 'Inconnu')
            maladies[m] = maladies.get(m, 0) + 1

        # Distribution par type de sol
        sols = {}
        for doc in docs:
            s = doc.get('sol', 'Inconnu')
            sols[s] = sols.get(s, 0) + 1

        # Tranches de rendement
        rendements = [doc.get('rendement_tonnes', 0) for doc in docs]
        tranches = {"0-5 t": 0, "5-10 t": 0, "10-20 t": 0, "20+ t": 0}
        for r in rendements:
            if r < 5:
                tranches["0-5 t"] += 1
            elif r < 10:
                tranches["5-10 t"] += 1
            elif r < 20:
                tranches["10-20 t"] += 1
            else:
                tranches["20+ t"] += 1

        return jsonify({
            "success": True,
            "data": {
                "maladies": maladies,
                "sols": sols,
                "tranches_rendement": tranches
            }
        })
    except Exception as e:
        return jsonify({"success": False, "error": str(e)}), 500


@app.route('/api/analyse/correlation', methods=['GET'])
def analyse_correlation():
    """
    Corrélation simple entre variables (pluviométrie vs rendement,
    engrais vs rendement, température vs rendement).
    """
    try:
        docs = list(collection.find({}, {'_id': 0}))
        if len(docs) < 2:
            return jsonify({"success": True, "correlations": {}, "message": "Pas assez de données"})

        def pearson(x, y):
            n = len(x)
            if n < 2:
                return 0
            mx, my = statistics.mean(x), statistics.mean(y)
            num = sum((xi - mx) * (yi - my) for xi, yi in zip(x, y))
            den_x = (sum((xi - mx) ** 2 for xi in x)) ** 0.5
            den_y = (sum((yi - my) ** 2 for yi in y)) ** 0.5
            if den_x == 0 or den_y == 0:
                return 0
            return round(num / (den_x * den_y), 3)

        rendements = [d.get('rendement_tonnes', 0) for d in docs]
        correlations = {
            "pluviometrie_rendement": {
                "label": "Pluviométrie ↔ Rendement",
                "valeur": pearson([d.get('pluviometrie_mm', 0) for d in docs], rendements),
                "description": "Corrélation entre les précipitations et le rendement"
            },
            "engrais_rendement": {
                "label": "Engrais ↔ Rendement",
                "valeur": pearson([d.get('engrais_kg', 0) for d in docs], rendements),
                "description": "Corrélation entre la quantité d'engrais et le rendement"
            },
            "temperature_rendement": {
                "label": "Température ↔ Rendement",
                "valeur": pearson([d.get('temperature_c', 0) for d in docs], rendements),
                "description": "Corrélation entre la température et le rendement"
            },
            "superficie_rendement": {
                "label": "Superficie ↔ Rendement",
                "valeur": pearson([d.get('superficie_ha', 0) for d in docs], rendements),
                "description": "Corrélation entre la superficie et le rendement total"
            }
        }

        return jsonify({"success": True, "correlations": correlations, "n": len(docs)})
    except Exception as e:
        return jsonify({"success": False, "error": str(e)}), 500

# ==========================================
# SYSTÈME D'AUTO-PING INTERNE (Anti-Veille)
# ==========================================
def keep_awake():
    # REMPLACE CECI PAR TON VRAI LIEN RENDER UNE FOIS DÉPLOYÉ
    url = "https://ngnintedemnguimtsoproelparfait24h2418.onrender.com" 
    
    while True:
        time.sleep(840)  # Fait une pause de 840 secondes (14 minutes)
        try:
            urllib.request.urlopen(url)
            print("⏰ [Auto-Ping] L'application s'est réveillée toute seule !")
        except Exception as e:
            print(f"❌ [Auto-Ping] Échec : {e}")

# Lancement du processus en arrière-plan (Daemon) pour ne pas bloquer Flask
ping_thread = threading.Thread(target=keep_awake, daemon=True)
ping_thread.start()
# ==========================================

if __name__ == '__main__':
    app.run(debug=True)
