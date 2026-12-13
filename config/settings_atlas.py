"""Configuración explícita para preparar Atlas antes de activarlo en .env."""
import os

os.environ['AGROKODIT_DATABASE_ENGINE'] = 'atlas'
from .settings import *
