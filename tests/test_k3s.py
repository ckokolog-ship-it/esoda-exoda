"""k3s/: ee-api in the cluster of the lab (ship.sh, deploy.sh, ee-api.yaml): no password in them, the port 8600."""
import os
import shutil
import subprocess

import pytest

K3S = os.path.join(os.path.dirname(__file__), '..', 'k3s')


def read(name):
    return open(os.path.join(K3S, name), encoding='utf-8').read()


def test_the_scripts_are_bash():
    for f in ('ship.sh', 'deploy.sh'):
        subprocess.run(['bash', '-n', os.path.join(K3S, f)], check=True)
        assert os.access(os.path.join(K3S, f), os.X_OK), f


@pytest.mark.skipif(not shutil.which('shellcheck'), reason='no shellcheck')
def test_shellcheck():
    subprocess.run(['shellcheck', os.path.join(K3S, 'ship.sh'), os.path.join(K3S, 'deploy.sh')], check=True)


def test_the_manifest():
    yaml = pytest.importorskip('yaml')
    docs = [d for d in yaml.safe_load_all(read('ee-api.yaml')) if d]
    kinds = {d['kind']: d for d in docs}
    assert set(kinds) == {'Namespace', 'Deployment', 'Service', 'PodDisruptionBudget'}
    assert all(d['metadata'].get('namespace', 'ee') == 'ee' for d in docs)
    svc = kinds['Service']['spec']
    assert svc['type'] == 'LoadBalancer' and svc['ports'][0]['port'] == 8600 and svc['ports'][0]['targetPort'] == 8095
    c = kinds['Deployment']['spec']['template']['spec']['containers'][0]
    env = {e['name']: e for e in c['env']}
    assert c['image'] == 'localhost/ee/ee-api:@TAG@' and env['EE_DB_URL']['value'] == '@DB_URL@'
    assert env['EE_DB_PASSWORD']['valueFrom']['secretKeyRef'] == {'name': 'ee-db', 'key': 'password'}
    assert env['EE_BANK_URL']['value'] == 'http://bk-api.bank.svc.cluster.local'
    assert env['EE_LINK_FILE']['value'] == '/etc/ee-link/link.properties'
    assert c['readinessProbe']['httpGet'] == {'path': '/api/health', 'port': 8095}


def test_ship_and_deploy_agree():
    s, d = read('ship.sh'), read('deploy.sh')
    assert 'IMAGE=localhost/ee/ee-api:$TAG' in s and 'ee-k3s' in s
    assert '(SERVICE_NAME=ee_rw)' in d and '"s#@TAG@#$TAG#g"' in d and 'N=ee' in d
    # the passwords: asked, from stdin to the Secret; never an argument, never a file of the repo
    assert 'read -rsp' in d and '--from-file=password=/dev/stdin' in d
    for t in (s, d, read('ee-api.yaml')):
        assert 'PASSWORD=' not in t.replace('EE_DB_PASSWORD', '')
    assert 'shred -u' in d


def test_the_image():
    t = open(os.path.join(K3S, '..', 'api', 'Dockerfile'), encoding='utf-8').read()
    assert 'COPY target/ee-api.jar' in t and 'USER ee' in t and '"ok\\":true' in t
