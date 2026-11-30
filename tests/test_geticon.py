"""图标下载服务单元测试 — services/importers/geticon.py

覆盖: 图标路径生成、缓存逻辑、下载触发。
使用 tmp_path + mock aiohttp 避免真实网络请求和磁盘污染。
"""

import asyncio
from unittest.mock import AsyncMock, MagicMock, patch

import aiohttp
import pytest

from services.importers.geticon import ICON_SIZE, _pending_groups, download_all, download_icon


class TestDownloadIconCacheHit:
    """download_icon — 缓存命中时跳过下载"""

    @pytest.mark.asyncio
    async def test_returns_true_when_png_exists(self, tmp_path):
        """图标 .png 已存在时返回 True，不发起 HTTP 请求，不覆盖已有文件"""
        icon_file = tmp_path / "12345.png"
        icon_file.write_bytes(b"existing_data")

        session = MagicMock()
        semaphore = asyncio.Semaphore(1)
        progress = [0, 0]

        with patch("services.importers.geticon.ICON_CACHE_DIR", tmp_path):
            result = await download_icon(session, 12345, semaphore, progress)

        assert result is True
        assert progress == [1, 0]  # total +1, new_downloads 不变
        session.get.assert_not_called()
        assert icon_file.read_bytes() == b"existing_data"  # 确保未被覆盖


class TestDownloadIconSuccess:
    """download_icon — 成功下载新图标"""

    @pytest.mark.asyncio
    async def test_downloads_and_writes_bytes(self, tmp_path):
        """HTTP 200 时将响应体写入 {type_id}.png，更新进度计数"""
        mock_resp = MagicMock()
        mock_resp.status = 200
        mock_resp.read = AsyncMock(return_value=b"fake_png_data")
        mock_cm = MagicMock()
        mock_cm.__aenter__ = AsyncMock(return_value=mock_resp)
        mock_cm.__aexit__ = AsyncMock(return_value=False)

        session = MagicMock()
        session.get = MagicMock(return_value=mock_cm)
        semaphore = asyncio.Semaphore(1)
        progress = [0, 0]

        with patch("services.importers.geticon.ICON_CACHE_DIR", tmp_path):
            result = await download_icon(session, 12345, semaphore, progress)

        assert result is True
        assert progress == [1, 1]  # total +1, new_downloads +1
        session.get.assert_called_once_with(
            f"https://images.evetech.net/types/12345/icon?size={ICON_SIZE}",
            timeout=aiohttp.ClientTimeout(total=15),
        )
        written = (tmp_path / "12345.png").read_bytes()
        assert written == b"fake_png_data"


class TestDownloadIconNoIcon:
    """download_icon — 服务器返回 404 时创建 .noicon 标记"""

    @pytest.mark.asyncio
    async def test_creates_noicon_marker_on_404(self, tmp_path):
        """HTTP 404 时创建 .noicon 标记文件避免重复请求，返回 False"""
        mock_resp = MagicMock()
        mock_resp.status = 404
        mock_cm = MagicMock()
        mock_cm.__aenter__ = AsyncMock(return_value=mock_resp)
        mock_cm.__aexit__ = AsyncMock(return_value=False)

        session = MagicMock()
        session.get = MagicMock(return_value=mock_cm)
        semaphore = asyncio.Semaphore(1)
        progress = [0, 0]

        with patch("services.importers.geticon.ICON_CACHE_DIR", tmp_path):
            result = await download_icon(session, 12345, semaphore, progress)

        assert result is False
        assert progress == [1, 0]  # total +1, new_downloads 不变

        noicon_file = tmp_path / "12345.noicon"
        assert noicon_file.exists(), "应创建 .noicon 标记文件"
        assert not (tmp_path / "12345.png").exists(), "不应创建 .png 文件"


class TestDownloadIconClientError:
    """download_icon — 网络异常时优雅降级"""

    @pytest.mark.asyncio
    async def test_returns_false_on_aiohttp_error(self, tmp_path):
        """aiohttp.ClientError 时重试 3 次后返回 False，不写任何文件"""
        session = MagicMock()
        session.get = MagicMock(side_effect=aiohttp.ClientError("Connection refused"))
        semaphore = asyncio.Semaphore(1)
        progress = [0, 0]

        with (
            patch("services.importers.geticon.ICON_CACHE_DIR", tmp_path),
            patch("services.importers.geticon.log"),  # 抑制错误日志
            patch("services.importers.geticon.asyncio.sleep", AsyncMock()),  # 跳过重试等待
        ):
            result = await download_icon(session, 12345, semaphore, progress)

        assert result is False
        assert session.get.call_count == 3, "瞬态错误应重试 3 次"
        assert not (tmp_path / "12345.png").exists()
        assert not (tmp_path / "12345.noicon").exists(), "瞬态失败不应标记 noicon"


class TestDownloadIconTransientRetry:
    """download_icon — 429/5xx 瞬态失败不写 .noicon（下次初始化可重试）"""

    @pytest.mark.asyncio
    async def test_429_does_not_write_noicon(self, tmp_path):
        """持续 429 → 3 次重试耗尽，返回 False 且不写 .noicon"""
        mock_resp = MagicMock()
        mock_resp.status = 429
        mock_resp.headers = {"Retry-After": "0"}
        mock_cm = MagicMock()
        mock_cm.__aenter__ = AsyncMock(return_value=mock_resp)
        mock_cm.__aexit__ = AsyncMock(return_value=False)

        session = MagicMock()
        session.get = MagicMock(return_value=mock_cm)
        semaphore = asyncio.Semaphore(1)
        progress = [0, 0]

        with (
            patch("services.importers.geticon.ICON_CACHE_DIR", tmp_path),
            patch("services.importers.geticon.asyncio.sleep", AsyncMock()),
        ):
            result = await download_icon(session, 12345, semaphore, progress)

        assert result is False
        assert session.get.call_count == 3
        assert not (tmp_path / "12345.noicon").exists(), "429 不应标记 noicon"
        assert not (tmp_path / "12345.png").exists()

    @pytest.mark.asyncio
    async def test_5xx_does_not_write_noicon(self, tmp_path):
        """持续 5xx → 3 次重试耗尽，返回 False 且不写 .noicon"""
        mock_resp = MagicMock()
        mock_resp.status = 500
        mock_resp.headers = {}
        mock_cm = MagicMock()
        mock_cm.__aenter__ = AsyncMock(return_value=mock_resp)
        mock_cm.__aexit__ = AsyncMock(return_value=False)

        session = MagicMock()
        session.get = MagicMock(return_value=mock_cm)
        semaphore = asyncio.Semaphore(1)
        progress = [0, 0]

        with (
            patch("services.importers.geticon.ICON_CACHE_DIR", tmp_path),
            patch("services.importers.geticon.asyncio.sleep", AsyncMock()),
        ):
            result = await download_icon(session, 12345, semaphore, progress)

        assert result is False
        assert session.get.call_count == 3
        assert not (tmp_path / "12345.noicon").exists()
        assert not (tmp_path / "12345.png").exists()

    @pytest.mark.asyncio
    async def test_400_writes_noicon(self, tmp_path):
        """HTTP 400（服务端拒绝该 type）→ 确定性失败：写 noicon 且不重试。

        EVE Image Server 对无图标/被拒的 type 返回 400（与 404 同为确定性），
        重试不会改变结果，避免大量 400 重复请求拖慢初始化。
        """
        mock_resp = MagicMock()
        mock_resp.status = 400
        mock_resp.headers = {}
        mock_cm = MagicMock()
        mock_cm.__aenter__ = AsyncMock(return_value=mock_resp)
        mock_cm.__aexit__ = AsyncMock(return_value=False)

        session = MagicMock()
        session.get = MagicMock(return_value=mock_cm)
        semaphore = asyncio.Semaphore(1)
        progress = [0, 0]

        with patch("services.importers.geticon.ICON_CACHE_DIR", tmp_path):
            result = await download_icon(session, 12345, semaphore, progress)

        assert result is False
        assert session.get.call_count == 1, "400 是确定性失败，不应重试"
        assert (tmp_path / "12345.noicon").exists(), "400 应标记 noicon"
        assert not (tmp_path / "12345.png").exists()

    @pytest.mark.asyncio
    async def test_429_then_success_writes_png(self, tmp_path):
        """429 后重试成功 → 写 png，不写 noicon"""
        mock_429 = MagicMock()
        mock_429.status = 429
        mock_429.headers = {"Retry-After": "0"}
        cm_429 = MagicMock()
        cm_429.__aenter__ = AsyncMock(return_value=mock_429)
        cm_429.__aexit__ = AsyncMock(return_value=False)

        mock_ok = MagicMock()
        mock_ok.status = 200
        mock_ok.read = AsyncMock(return_value=b"png_data")
        cm_ok = MagicMock()
        cm_ok.__aenter__ = AsyncMock(return_value=mock_ok)
        cm_ok.__aexit__ = AsyncMock(return_value=False)

        session = MagicMock()
        session.get = MagicMock(side_effect=[cm_429, cm_ok])
        semaphore = asyncio.Semaphore(1)
        progress = [0, 0]

        with (
            patch("services.importers.geticon.ICON_CACHE_DIR", tmp_path),
            patch("services.importers.geticon.asyncio.sleep", AsyncMock()),
        ):
            result = await download_icon(session, 12345, semaphore, progress)

        assert result is True
        assert session.get.call_count == 2
        assert (tmp_path / "12345.png").read_bytes() == b"png_data"
        assert not (tmp_path / "12345.noicon").exists()


class TestDownloadAllFilter:
    """download_all — 过滤已有图标并分批下载"""

    @pytest.mark.asyncio
    async def test_filters_existing_and_tracks_progress(self, tmp_path):
        """已有 .png / .noicon 被跳过，只下载缺失的 type_id，进度正确"""
        # ── 准备缓存目录 ──
        (tmp_path / "1.png").touch()  # 已有图标 → 跳过
        (tmp_path / "3.noicon").touch()  # 无图标标记 → 跳过
        # type_ids: 1(有png), 2(缺), 3(有noicon), 4(缺), 5(缺)
        type_ids = [1, 2, 3, 4, 5]

        # mock session.get 对所有请求返回 200
        mock_resp = MagicMock()
        mock_resp.status = 200
        mock_resp.read = AsyncMock(return_value=b"fake_png_data")
        mock_cm = MagicMock()
        mock_cm.__aenter__ = AsyncMock(return_value=mock_resp)
        mock_cm.__aexit__ = AsyncMock(return_value=False)

        session = MagicMock()
        session.get = MagicMock(return_value=mock_cm)

        with (
            patch("services.importers.geticon.ICON_CACHE_DIR", tmp_path),
            patch("services.importers.geticon.log"),
            patch("services.importers.geticon._load_type_icon_map", return_value={}),
        ):
            await download_all(session, type_ids)

        # 只有 2, 4, 5 被下载（1 和 3 因缓存跳过）
        assert (tmp_path / "2.png").exists(), "type_id 2 应被下载"
        assert (tmp_path / "4.png").exists(), "type_id 4 应被下载"
        assert (tmp_path / "5.png").exists(), "type_id 5 应被下载"
        assert (tmp_path / "1.png").read_bytes() == b"", "type_id 1 不应被覆盖"
        assert not (tmp_path / "3.png").exists(), "type_id 3 不应有 .png（有 .noicon）"


class TestDownloadAllOnlyMissing:
    """download_all — 只处理缺失组（修「本来只缺 3000，看起来却在全部重下」）

    老实现把全部 type_ids（约 2 万，含大量已缓存的）都放进队列、进度也按全部计数，
    已缓存的虽然不发请求但进度从 0 走到 2 万 —— 界面上就是「又从头下了一遍」。
    """

    @pytest.mark.asyncio
    async def test_all_cached_skips_queue_entirely(self, tmp_path):
        """全部已缓存 → 一个请求都不发，并且直接上报「已全部就绪」。"""
        (tmp_path / "1.png").touch()
        (tmp_path / "3.noicon").touch()
        session = MagicMock()
        messages: list[tuple[int, str]] = []

        with (
            patch("services.importers.geticon.ICON_CACHE_DIR", tmp_path),
            patch("services.importers.geticon.log"),
            patch("services.importers.geticon._load_type_icon_map", return_value={}),
        ):
            await download_all(session, [1, 3], progress_cb=lambda pct, msg: messages.append((pct, msg)))

        session.get.assert_not_called()
        assert messages[-1] == (100, "图标已全部就绪")

    @pytest.mark.asyncio
    async def test_progress_counts_only_missing_types(self, tmp_path):
        """5 个里缺 2 个 → 进度是「图标 2/2」，不是 5 —— 用户看到的总数就是缺失数。"""
        (tmp_path / "1.png").touch()
        (tmp_path / "3.noicon").touch()
        (tmp_path / "5.png").touch()
        mock_resp = MagicMock()
        mock_resp.status = 200
        mock_resp.read = AsyncMock(return_value=b"png")
        mock_cm = MagicMock()
        mock_cm.__aenter__ = AsyncMock(return_value=mock_resp)
        mock_cm.__aexit__ = AsyncMock(return_value=False)
        session = MagicMock()
        session.get = MagicMock(return_value=mock_cm)
        messages: list[tuple[int, str]] = []

        with (
            patch("services.importers.geticon.ICON_CACHE_DIR", tmp_path),
            patch("services.importers.geticon.log"),
            patch("services.importers.geticon._load_type_icon_map", return_value={}),
        ):
            await download_all(session, [1, 2, 3, 4, 5], progress_cb=lambda pct, msg: messages.append((pct, msg)))

        assert messages[-1] == (100, "图标 2/2")
        assert session.get.call_count == 2, "只有 2 和 4 缺，别去请求已缓存的 1/3/5"


def test_pending_groups_keeps_group_with_missing_duplicate(tmp_path):
    """组代表有 png、但组内还有 type 缺复制件时，这组仍要处理（补复制不发请求）。"""
    (tmp_path / "100.png").touch()
    (tmp_path / "300.noicon").touch()
    names = {path.name for path in tmp_path.iterdir()}
    groups = {500: [100, 101], 600: [200], 700: [300]}

    pending = _pending_groups(groups, names)

    # 第三个元素是「这组缺几个文件」：500 组缺 101 一个，600 组缺 200 一个
    assert [(icon_id, missing) for icon_id, _tids, missing in pending] == [(500, 1), (600, 1)]
