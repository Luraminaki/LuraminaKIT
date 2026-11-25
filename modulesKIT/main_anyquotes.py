#!/usr/bin/env python3
"""Launcher of the anyquotes module (random quotes).

@author: Luraminaki
"""

from modulesKIT.modules.anyquotes import api_views
from modulesKIT.modules.helpers.generic_app import generic_launcher

if __name__ == "__main__":
    generic_launcher(__file__, api_views.QuotesView)
