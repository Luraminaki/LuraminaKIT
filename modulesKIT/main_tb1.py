#!/usr/bin/env python3
"""Launcher of the tb1 module (Terra Battle 1 companion).

@author: Luraminaki
"""

from modulesKIT.modules.helpers.generic_app import generic_launcher
from modulesKIT.modules.tb1 import api_views

if __name__ == "__main__":
    generic_launcher(__file__, api_views.TB1View)
