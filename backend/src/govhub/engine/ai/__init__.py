"""Real AI-provider internals: document text extraction and the LangGraph
extraction agent. Kept separate from app/ai_provider.py so that module stays
a thin, stable interface (AIProvider ABC + StubAIProvider + provider
selection) that every caller in the codebase depends on — this package holds
the actual implementation detail behind AzureOpenAIProvider, swappable
without touching the interface."""
