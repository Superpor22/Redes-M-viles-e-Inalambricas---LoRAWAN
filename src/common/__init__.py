"""Paths compartidos del proyecto lorawan_gateway."""

import os

REPO_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), '..', '..'))
IQ_DIR = os.path.join(REPO_DIR, 'iq')
SRC_DIR = os.path.join(REPO_DIR, 'src')
TESTS_DIR = os.path.join(REPO_DIR, 'tests')

def ensure_iq_dir():
    os.makedirs(IQ_DIR, exist_ok=True)
