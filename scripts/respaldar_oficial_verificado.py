"""Respaldo íntegro y verificable de la base oficial. Nunca escribe en Atlas."""
import gzip
import hashlib
import json
import os
import sys
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RAIZ))
os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'config.settings')
import django
django.setup()
from bson import json_util
from django.db import connection
from django.utils import timezone
from pymongo.read_concern import ReadConcern

assert connection.vendor == 'mongodb' and connection.settings_dict['NAME'] == 'agrokodit'
bd = connection.database
colecciones = list(bd.list_collections())
metadatos = {}
for info in colecciones:
    nombre = info['name']
    if not nombre.startswith('system.'):
        metadatos[nombre] = {'opciones': info.get('options', {}), 'indices': list(bd[nombre].list_indexes())}
contenido = {'base': 'agrokodit', 'fecha': timezone.now(), 'colecciones': {}}
with bd.client.start_session() as sesion:
    with sesion.start_transaction(read_concern=ReadConcern('snapshot')):
        for nombre, meta in metadatos.items():
            contenido['colecciones'][nombre] = {**meta, 'documentos': list(bd[nombre].find({}, session=sesion))}
marca = timezone.localtime().strftime('%Y%m%d_%H%M%S_%f')
ruta = RAIZ / 'backups' / ('oficial_completa_' + marca + '.json.gz')
original = json_util.dumps(contenido, json_options=json_util.CANONICAL_JSON_OPTIONS, sort_keys=True).encode('utf-8')
with gzip.open(ruta, 'wb') as archivo:
    archivo.write(original)
with gzip.open(ruta, 'rb') as archivo:
    restaurado = archivo.read()
assert hashlib.sha256(original).digest() == hashlib.sha256(restaurado).digest()
leido = json_util.loads(restaurado.decode('utf-8'))
manifesto = {'base': 'agrokodit', 'respaldo': str(ruta.relative_to(RAIZ)), 'verificado': True,
             'sha256_comprimido': hashlib.sha256(ruta.read_bytes()).hexdigest(),
             'sha256_contenido': hashlib.sha256(original).hexdigest(), 'colecciones': {}}
for nombre, datos in contenido['colecciones'].items():
    recuperados = leido['colecciones'][nombre]['documentos']
    assert len(datos['documentos']) == len(recuperados)
    manifesto['colecciones'][nombre] = {'cantidad': len(recuperados), 'documentos': {
        str(doc['_id']): hashlib.sha256(json_util.dumps(doc, json_options=json_util.CANONICAL_JSON_OPTIONS, sort_keys=True).encode()).hexdigest()
        for doc in recuperados}}
manifesto_ruta = ruta.with_suffix('').with_suffix('.manifest.json')
manifesto_ruta.write_text(json.dumps(manifesto, indent=2, ensure_ascii=False), encoding='utf-8')
(RAIZ/'pruebas/respaldo_auditoria_actual.json').write_text(json.dumps({'manifesto': str(manifesto_ruta.relative_to(RAIZ))}), encoding='utf-8')
print(json.dumps({'respaldo': str(ruta.relative_to(RAIZ)), 'manifesto': str(manifesto_ruta.relative_to(RAIZ)),
                  'verificado': True, 'colecciones': len(manifesto['colecciones']),
                  'documentos': sum(d['cantidad'] for d in manifesto['colecciones'].values())}, ensure_ascii=False))
