#!/usr/bin/env python3
"""Launcher of the llm module (chat through a local OpenAI-compatible server).

@author: Luraminaki
"""

from modulesKIT.modules.helpers.generic_app import generic_launcher
from modulesKIT.modules.llm import api_views

if __name__ == "__main__":
    generic_launcher(__file__, api_views.LlmView)
