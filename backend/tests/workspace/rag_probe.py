from app.services.rag import RagService


class ObservedSearch(RagService):
    """Read the ranking from the same invocation, including its SQL tie breaks."""

    async def _search(self, *args, **kwargs):
        self.fused = []
        return await super()._search(*args, **kwargs)

    async def _search_by_keywords(self, *args, **kwargs):
        hits = await super()._search_by_keywords(*args, **kwargs)
        if not self.fused:
            self.lexical = hits
        return hits

    async def _search_by_local_vector(self, *args, **kwargs):
        self.dense = await super()._search_by_local_vector(*args, **kwargs)
        return self.dense

    async def _rerank(self, query, candidates, limit):
        self.fused = candidates
        return await super()._rerank(query, candidates, limit)
