import httpx
import pytest

from osu_skill_lab.application.sources import MirrorError
from osu_skill_lab.infrastructure.hinamizawa import HinamizawaClient


@pytest.mark.parametrize(
    ("status", "code", "retry"),
    [
        (403, "mirror_forbidden", False),
        (401, "mirror_forbidden", False),
        (429, "mirror_rate_limited", True),
        (503, "mirror_unavailable", True),
    ],
)
async def test_daily_wait_or_refusal(status: int, code: str, retry: bool) -> None:
    def respond(request: httpx.Request) -> httpx.Response:
        assert request.url.params["sort"] == "ranked_desc"
        return httpx.Response(status, headers={"Retry-After": "120"})

    async with httpx.AsyncClient(transport=httpx.MockTransport(respond)) as http:
        api = HinamizawaClient(http=http)
        with pytest.raises(MirrorError) as error:
            await api.ranked_page(1)
        assert error.value.code == code
        assert error.value.retryable == retry
        if retry:
            assert error.value.retry_after == 120
