import threading
from pathlib import Path
import pytest
from pydantic import ValidationError

from backend.app.downloader import TaskManager
from backend.app.schemas import (
    AudioBitrate,
    BatchCreateTasksRequest,
    CreateDownloadTaskRequest,
    DownloadMode,
    VideoQuality,
)


def test_timestamp_validation_rules():
    # Valid MM:SS and HH:MM:SS
    req = CreateDownloadTaskRequest(
        url="https://www.youtube.com/watch?v=dQw4w9WgXcQ",
        start_time="01:15",
        end_time="03:40",
    )
    assert req.start_time == "01:15"
    assert req.end_time == "03:40"

    req_hms = BatchCreateTasksRequest(
        raw_text="https://www.youtube.com/watch?v=dQw4w9WgXcQ",
        start_time="00:01:15",
        end_time="01:02:03",
    )
    assert req_hms.start_time == "00:01:15"
    assert req_hms.end_time == "01:02:03"

    # Invalid format rejected
    with pytest.raises(ValidationError):
        CreateDownloadTaskRequest(
            url="https://www.youtube.com/watch?v=dQw4w9WgXcQ",
            start_time="99:99",
        )

    # start_time >= end_time rejected
    with pytest.raises(ValidationError):
        CreateDownloadTaskRequest(
            url="https://www.youtube.com/watch?v=dQw4w9WgXcQ",
            start_time="05:00",
            end_time="02:00",
        )


def test_ydl_opts_time_range_trimming(tmp_path: Path):
    mgr = TaskManager(allowed_roots=[tmp_path])
    req = CreateDownloadTaskRequest(
        url="https://www.youtube.com/watch?v=dQw4w9WgXcQ",
        mode=DownloadMode.VIDEO,
        video_quality=VideoQuality.P1080,
        start_time="01:15",
        end_time="03:40",
    )
    opts = mgr._build_ydl_options(
        task_id="trim-task-1",
        request=req,
        output_dir=tmp_path,
        cancel_event=threading.Event(),
        ffmpeg_path=None,
    )

    assert opts["force_keyframes_at_cuts"] is True
    assert callable(opts["download_ranges"])
    ranges = list(opts["download_ranges"]({"duration": 600}, None))
    assert ranges == [{"start_time": 75.0, "end_time": 220.0}]
    assert "[%(section_start)s-%(section_end)s]" in opts["outtmpl"]


def test_ydl_opts_open_ended_range(tmp_path: Path):
    mgr = TaskManager(allowed_roots=[tmp_path])
    req = CreateDownloadTaskRequest(
        url="https://www.youtube.com/watch?v=dQw4w9WgXcQ",
        mode=DownloadMode.MP3,
        audio_bitrate=AudioBitrate.B192,
        start_time="00:30",
        end_time=None,
    )
    opts = mgr._build_ydl_options(
        task_id="trim-task-2",
        request=req,
        output_dir=tmp_path,
        cancel_event=threading.Event(),
        ffmpeg_path=None,
    )
    ranges = list(opts["download_ranges"]({"duration": 600}, None))
    assert ranges == [{"start_time": 30.0, "end_time": float("inf")}]


def test_ydl_opts_chapters_embedding_and_splitting(tmp_path: Path):
    mgr = TaskManager(allowed_roots=[tmp_path])

    # 1. embed_chapters=True, split_chapters=False, embed_metadata=False
    req_embed = CreateDownloadTaskRequest(
        url="https://www.youtube.com/watch?v=dQw4w9WgXcQ",
        mode=DownloadMode.VIDEO,
        embed_metadata=False,
        embed_chapters=True,
        split_chapters=False,
    )
    opts_embed = mgr._build_ydl_options(
        task_id="chap-embed",
        request=req_embed,
        output_dir=tmp_path,
        cancel_event=threading.Event(),
        ffmpeg_path=None,
    )
    meta_pps = [pp for pp in opts_embed.get("postprocessors", []) if pp.get("key") == "FFmpegMetadata"]
    assert len(meta_pps) == 1
    assert meta_pps[0]["add_chapters"] is True
    assert meta_pps[0]["add_metadata"] is False

    # 2. split_chapters=True -> chapter template & FFmpegSplitChapters
    req_split = CreateDownloadTaskRequest(
        url="https://www.youtube.com/watch?v=dQw4w9WgXcQ",
        mode=DownloadMode.MP3,
        split_chapters=True,
        embed_chapters=True,
    )
    opts_split = mgr._build_ydl_options(
        task_id="chap-split",
        request=req_split,
        output_dir=tmp_path,
        cancel_event=threading.Event(),
        ffmpeg_path=None,
    )
    assert isinstance(opts_split["outtmpl"], dict)
    assert "%(section_number)02d %(section_title)s" in opts_split["outtmpl"]["chapter"]
    pp_keys = [pp.get("key") for pp in opts_split["postprocessors"]]
    assert "FFmpegSplitChapters" in pp_keys
