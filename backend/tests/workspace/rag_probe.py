from app.services.rag import RagService


class ObservedSearch(RagService):
    """Read the ranking from the same invocation, including its SQL tie breaks."""

    async def _search_by_keywords(self, *args, **kwargs):
        self.lexical = await super()._search_by_keywords(*args, **kwargs)
        return self.lexical

    async def _search_by_local_vector(self, *args, **kwargs):
        self.dense = await super()._search_by_local_vector(*args, **kwargs)
        return self.dense

    async def _rerank(self, query, candidates, limit):
        self.fused = candidates
        return await super()._rerank(query, candidates, limit)
