import os
from bson import ObjectId
from bson.errors import InvalidId
from flask import Flask, jsonify, render_template, request
from pymongo import MongoClient
from pymongo.errors import PyMongoError

app = Flask(__name__)

MONGO_URI = os.environ.get("MONGO_URI", "mongodb://localhost:27017/")
cliente = MongoClient(MONGO_URI, serverSelectionTimeoutMS=5000)
db = cliente["botanicare_db"]

coleccion_lotes = db["lotes"]
coleccion_tareas = db["tareas"]
coleccion_alu = db["alu"]
coleccion_registros = db["registros"]


def serializar(doc):
    if not doc:
        return doc
    copia = dict(doc)
    if "_id" in copia:
        copia["_id"] = str(copia["_id"])
    return copia


def obtener_coleccion(nombre):
    mapa = {
        "lotes": coleccion_lotes,
        "tareas": coleccion_tareas,
        "alu": coleccion_alu,
        "registros": coleccion_registros,
    }
    return mapa.get((nombre or "").lower())


def obtener_rol_peticion():
    cuerpo = request.get_json(silent=True) or {}
    return str(request.headers.get("X-Rol") or cuerpo.get("rol") or "").strip().lower()


@app.route("/")
@app.route("/index.html")
def inicio():
    return render_template("index.html")


@app.route("/a")
@app.route("/a.html")
def vista_a():
    return render_template("a.html")


@app.route("/di")
@app.route("/di.html")
def vista_di():
    return render_template("di.html")


@app.route("/lotes")
@app.route("/lotes.html")
def vista_lotes():
    try:
        lotes = [serializar(d) for d in coleccion_lotes.find()]
    except PyMongoError:
        lotes = []
    return render_template("lotes.html", lotes=lotes)


@app.route("/tareas")
@app.route("/tareas.html")
def vista_tareas():
    try:
        tareas = [serializar(d) for d in coleccion_tareas.find()]
    except PyMongoError:
        tareas = []
    return render_template("tareas.html", tareas=tareas)


@app.route("/api/alu/registro", methods=["POST"])
def registrar_alumno():
    payload = request.get_json(silent=True) or request.form.to_dict()
    if not payload:
        return jsonify({"error": "No se enviaron datos"}), 400

    nombre = " ".join(str(payload.get("nombre", "")).strip().split())
    grupo = str(payload.get("grupo", "")).strip().upper()
    semestre = str(payload.get("semestre", "")).strip()
    especialidad = str(payload.get("especialidad", "")).strip()
    numero_control = str(payload.get("numero_control", "")).strip()

    if not all([nombre, grupo, semestre, especialidad, numero_control]):
        return jsonify({"error": "Faltan datos obligatorios del alumno"}), 400

    partes_nombre = [p for p in nombre.split(" ") if p]
    if len(partes_nombre) < 3 or any(len(p) < 2 for p in partes_nombre):
        return jsonify({"error": "Escribe nombre y dos apellidos (mínimo 3 palabras)"}), 400

    datos_limpios = {
        "nombre": nombre,
        "grupo": grupo,
        "semestre": semestre,
        "especialidad": especialidad,
        "numero_control": numero_control,
    }

    try:
        coleccion_alu.update_one(
            {"numero_control": numero_control},
            {"$set": datos_limpios},
            upsert=True,
        )
        doc = coleccion_alu.find_one({"numero_control": numero_control})
        return jsonify(serializar(doc)), 201
    except PyMongoError as exc:
        return jsonify({"error": "Error en base de datos", "detalle": str(exc)}), 503


@app.route("/api/<coleccion>", methods=["GET"])
def listar_datos(coleccion):
    col = obtener_coleccion(coleccion)
    if col is None:
        return jsonify({"error": "Colección no encontrada"}), 404
    try:
        datos = [serializar(d) for d in col.find()]
        return jsonify(datos), 200
    except PyMongoError as exc:
        return jsonify({"error": "Error en base de datos", "detalle": str(exc)}), 503


@app.route("/api/<coleccion>", methods=["POST"])
def guardar_dato(coleccion):
    col = obtener_coleccion(coleccion)
    if col is None:
        return jsonify({"error": "Colección no encontrada"}), 404

    payload = request.get_json(silent=True) or request.form.to_dict()
    if not payload:
        return jsonify({"error": "No se enviaron datos"}), 400

    try:
        if coleccion.lower() == "tareas" and payload.get("id"):
            col.update_one({"id": payload["id"]}, {"$set": payload}, upsert=True)
            doc = col.find_one({"id": payload["id"]})
            return jsonify(serializar(doc)), 201

        if coleccion.lower() == "lotes" and payload.get("numero") is not None:
            num_str = str(payload["numero"])
            payload["numero"] = num_str
            col.update_one({"numero": num_str}, {"$set": payload}, upsert=True)
            doc = col.find_one({"numero": num_str})
            return jsonify(serializar(doc)), 201

        res = col.insert_one(payload)
        creado = col.find_one({"_id": res.inserted_id})
        return jsonify(serializar(creado)), 201
    except PyMongoError as exc:
        return jsonify({"error": "Error en base de datos", "detalle": str(exc)}), 503


@app.route("/api/<coleccion>/<item_id>", methods=["PUT", "PATCH"])
def actualizar_dato(coleccion, item_id):
    col = obtener_coleccion(coleccion)
    if col is None:
        return jsonify({"error": "Colección no encontrada"}), 404

    payload = request.get_json(silent=True) or request.form.to_dict()
    if not payload:
        return jsonify({"error": "No se enviaron datos"}), 400

    payload.pop("_id", None)

    try:
        try:
            oid = ObjectId(item_id)
            res = col.update_one({"_id": oid}, {"$set": payload})
            if res.matched_count > 0:
                doc = col.find_one({"_id": oid})
                return jsonify(serializar(doc)), 200
        except InvalidId:
            pass

        res_id = col.update_one({"id": item_id}, {"$set": payload})
        if res_id.matched_count == 0:
            return jsonify({"error": "Registro no encontrado"}), 404

        doc = col.find_one({"id": item_id})
        return jsonify(serializar(doc)), 200
    except PyMongoError as exc:
        return jsonify({"error": "Error en base de datos", "detalle": str(exc)}), 503


@app.route("/api/<coleccion>/<item_id>", methods=["DELETE"])
def borrar_dato(coleccion, item_id):
    col = obtener_coleccion(coleccion)
    if col is None:
        return jsonify({"error": "Colección no encontrada"}), 404

    if coleccion.lower() == "alu" and obtener_rol_peticion() != "direccion":
        return jsonify({"error": "Solo Dirección tiene permiso para borrar alumnos"}), 403

    try:
        try:
            oid = ObjectId(item_id)
            res = col.delete_one({"_id": oid})
            if res.deleted_count > 0:
                return jsonify({"ok": True, "eliminado": item_id}), 200
        except InvalidId:
            pass

        if coleccion.lower() == "alu":
            res_ctrl = col.delete_one({"numero_control": str(item_id)})
            if res_ctrl.deleted_count > 0:
                return jsonify({"ok": True, "eliminado": item_id}), 200

        res_id = col.delete_one({"id": item_id})
        if res_id.deleted_count > 0:
            return jsonify({"ok": True, "eliminado": item_id}), 200

        return jsonify({"error": "Registro no encontrado"}), 404
    except PyMongoError as exc:
        return jsonify({"error": "Error en base de datos", "detalle": str(exc)}), 503


if __name__ == "__main__":
    puerto = int(os.environ.get("PORT", 5000))
    debug_mode = os.environ.get("FLASK_DEBUG", "0") == "1"
    app.run(host="0.0.0.0", debug=debug_mode, port=puerto)