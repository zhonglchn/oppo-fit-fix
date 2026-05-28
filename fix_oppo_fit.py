#!/usr/bin/env python3
"""
OppoFitFix — 修复 OPPO 健康导出的 FIT，并生成 iGPSport 网页可导入的 FIT / TCX / GPX。

OPPO 导出常见问题：
  - 消息顺序错误（session/lap 在 record 前）
  - 缺少 activity、timer event
  - file_id 时间戳与运动时间不一致
  - 12 字节文件头（无 header CRC），部分平台要求 14 字节

用法：
  python fix_oppo_fit.py Cycling_xxx.fit
  python fix_oppo_fit.py *.fit                          # 批量：当前目录所有 fit
  python fix_oppo_fit.py --dir /path/to/fits            # 批量：指定目录
  python fix_oppo_fit.py a.fit b.fit --format fit       # 批量且仅输出 FIT
"""

from __future__ import annotations

import argparse
import struct
import sys
import xml.etree.ElementTree as ET
from datetime import datetime, timezone
from pathlib import Path
from xml.dom import minidom

from fit_tool.fit_file import FitFile
from fit_tool.fit_file_builder import FitFileBuilder
from fit_tool.fit_file_header import FitFileHeader
from fit_tool.fit_file_builder import calc_crc, calc_records_size
from fit_tool.profile.messages.activity_message import ActivityMessage
from fit_tool.profile.messages.device_info_message import DeviceInfoMessage
from fit_tool.profile.messages.event_message import EventMessage
from fit_tool.profile.messages.file_id_message import FileIdMessage
from fit_tool.profile.messages.lap_message import LapMessage
from fit_tool.profile.messages.record_message import RecordMessage
from fit_tool.profile.messages.session_message import SessionMessage
from fit_tool.profile.profile_type import (
    Activity,
    DeviceIndex,
    Event,
    EventType,
    FileType,
    Manufacturer,
    Sport,
    SubSport,
)
GARMIN_PRODUCT_EDGE_530 = 4313


def _copy_message_fields(src, dst, skip: frozenset[str] = frozenset()) -> None:
    for field in src.fields:
        name = field.name
        if name in skip or not field.is_valid():
            continue
        try:
            setattr(dst, name, getattr(src, name))
        except (AttributeError, TypeError, ValueError):
            pass


def _collect_messages(fit: FitFile):
    records: list[RecordMessage] = []
    laps: list[LapMessage] = []
    session: SessionMessage | None = None
    file_id: FileIdMessage | None = None

    for rec in fit.records:
        msg = rec.message
        if isinstance(msg, FileIdMessage):
            file_id = msg
        elif isinstance(msg, RecordMessage):
            records.append(msg)
        elif isinstance(msg, LapMessage):
            laps.append(msg)
        elif isinstance(msg, SessionMessage):
            session = msg

    return file_id, records, laps, session


def _ms_to_utc(ms: int) -> datetime:
    return datetime.fromtimestamp(ms / 1000.0, tz=timezone.utc)


def _iso_z(dt: datetime) -> str:
    return dt.strftime("%Y-%m-%dT%H:%M:%SZ")


def _is_valid_gps(lat: float | None, lon: float | None) -> bool:
    """过滤 OPPO 导出中常见的无效坐标（如 180° 占位值）。"""
    if lat is None or lon is None:
        return False
    if abs(lat) > 90 or abs(lon) > 180:
        return False
    # semicircle 无效值解码后接近 ±180°
    if abs(lat) >= 89.0 and abs(lon) >= 179.0:
        return False
    if lat == 0.0 and lon == 0.0:
        return False
    return True


def _build_messages(
    file_id: FileIdMessage | None,
    records: list[RecordMessage],
    laps: list[LapMessage],
    session: SessionMessage,
    *,
    single_lap: bool = False,
) -> list:
    start_ms = records[0].timestamp or session.start_time
    end_ms = records[-1].timestamp or (
        session.start_time + int((session.total_timer_time or 0) * 1000)
    )
    timer_sec = session.total_timer_time or (end_ms - start_ms) / 1000.0
    num_laps = 1 if single_lap or not laps else len(laps)

    messages = []

    fid = FileIdMessage()
    if file_id:
        _copy_message_fields(file_id, fid)
    fid.type = FileType.ACTIVITY
    fid.manufacturer = Manufacturer.GARMIN
    fid.garmin_product = GARMIN_PRODUCT_EDGE_530
    fid.product = GARMIN_PRODUCT_EDGE_530
    fid.time_created = start_ms  # 与运动开始时间一致
    fid.serial_number = fid.serial_number or 1234567890
    messages.append(fid)

    dev = DeviceInfoMessage()
    dev.timestamp = start_ms
    dev.device_index = DeviceIndex.CREATOR
    dev.manufacturer = Manufacturer.GARMIN
    dev.garmin_product = GARMIN_PRODUCT_EDGE_530
    dev.product = GARMIN_PRODUCT_EDGE_530
    dev.software_version = 520  # 显示为 5.20
    messages.append(dev)

    ev_start = EventMessage()
    ev_start.timestamp = start_ms
    ev_start.event = Event.TIMER
    ev_start.event_type = EventType.START
    messages.append(ev_start)

    for src_rec in records:
        rec = RecordMessage()
        skip = frozenset()
        if not _is_valid_gps(src_rec.position_lat, src_rec.position_long):
            skip = frozenset({"position_lat", "position_long"})
        _copy_message_fields(src_rec, rec, skip=skip)
        messages.append(rec)

    ev_stop = EventMessage()
    ev_stop.timestamp = end_ms
    ev_stop.event = Event.TIMER
    ev_stop.event_type = EventType.STOP
    messages.append(ev_stop)

    if single_lap or not laps:
        lap = LapMessage()
        lap.timestamp = end_ms
        lap.start_time = start_ms
        lap.total_timer_time = timer_sec
        lap.total_elapsed_time = timer_sec
        lap.total_distance = session.total_distance or 0
        if session.total_calories:
            lap.total_calories = session.total_calories
        if session.avg_heart_rate:
            lap.avg_heart_rate = session.avg_heart_rate
        if session.max_heart_rate:
            lap.max_heart_rate = session.max_heart_rate
        if session.enhanced_avg_speed or session.avg_speed:
            lap.enhanced_avg_speed = session.enhanced_avg_speed or session.avg_speed
            lap.avg_speed = session.avg_speed or session.enhanced_avg_speed
        if session.enhanced_max_speed or session.max_speed:
            lap.enhanced_max_speed = session.enhanced_max_speed or session.max_speed
            lap.max_speed = session.max_speed or session.enhanced_max_speed
        lap.sport = Sport.CYCLING
        lap.sub_sport = SubSport.ROAD
        lap.event = Event.LAP
        lap.event_type = EventType.STOP
        messages.append(lap)
    else:
        for src_lap in laps:
            lap = LapMessage()
            _copy_message_fields(src_lap, lap)
            if lap.sport is None:
                lap.sport = Sport.CYCLING
            messages.append(lap)

    sess = SessionMessage()
    _copy_message_fields(session, sess)
    sess.sport = Sport.CYCLING
    sess.sub_sport = SubSport.ROAD
    sess.start_time = start_ms
    sess.timestamp = end_ms
    sess.total_timer_time = timer_sec
    sess.total_elapsed_time = timer_sec
    sess.num_laps = num_laps
    if sess.total_distance is None and session.total_distance:
        sess.total_distance = session.total_distance
    messages.append(sess)

    act = ActivityMessage()
    act.timestamp = end_ms
    act.total_timer_time = timer_sec
    act.num_sessions = 1
    act.type = Activity.MANUAL
    act.event = Event.ACTIVITY
    act.event_type = EventType.STOP
    messages.append(act)

    return messages


def _write_garmin_fit(messages: list, dst_path: Path) -> None:
    """写入带 14 字节头 + 正确 CRC 的 FIT（Garmin 设备标准格式）。"""
    builder = FitFileBuilder(auto_define=True, min_string_size=20)
    for msg in messages:
        builder.add(msg)

    records_size = calc_records_size(builder.records)
    header = FitFileHeader(records_size=records_size, gen_crc=True)
    crc = calc_crc(header, builder.records)
    fit = FitFile(header, builder.records, crc)
    dst_path.parent.mkdir(parents=True, exist_ok=True)
    fit.to_file(str(dst_path))


def export_tcx(
    records: list[RecordMessage],
    session: SessionMessage,
    dst_path: Path,
    start_ms: int,
    end_ms: int,
) -> None:
    """导出 Garmin Training Center XML（iGPSport 网页导入兼容性最好）。"""
    NS = "http://www.garmin.com/xmlschemas/TrainingCenterDatabase/v2"
    ET.register_namespace("", NS)

    tcd = ET.Element(f"{{{NS}}}TrainingCenterDatabase")
    activities = ET.SubElement(tcd, f"{{{NS}}}Activities")
    activity = ET.SubElement(activities, f"{{{NS}}}Activity", Sport="Biking")
    ET.SubElement(activity, f"{{{NS}}}Id").text = _iso_z(_ms_to_utc(start_ms))

    timer_sec = session.total_timer_time or (end_ms - start_ms) / 1000.0
    lap = ET.SubElement(
        activity,
        f"{{{NS}}}Lap",
        StartTime=_iso_z(_ms_to_utc(start_ms)),
    )
    ET.SubElement(lap, f"{{{NS}}}TotalTimeSeconds").text = f"{timer_sec:.1f}"
    if session.total_distance:
        ET.SubElement(lap, f"{{{NS}}}DistanceMeters").text = f"{session.total_distance:.1f}"
    if session.total_calories:
        ET.SubElement(lap, f"{{{NS}}}Calories").text = str(int(session.total_calories))
    if session.avg_heart_rate:
        ET.SubElement(lap, f"{{{NS}}}AverageHeartRateBpm").text = str(
            int(session.avg_heart_rate)
        )
    if session.max_heart_rate:
        ET.SubElement(lap, f"{{{NS}}}MaximumHeartRateBpm").text = str(
            int(session.max_heart_rate)
        )

    track = ET.SubElement(lap, f"{{{NS}}}Track")
    points_with_gps = 0
    for rec in records:
        if rec.timestamp is None:
            continue
        tp = ET.SubElement(track, f"{{{NS}}}Trackpoint")
        ET.SubElement(tp, f"{{{NS}}}Time").text = _iso_z(_ms_to_utc(rec.timestamp))

        lat = getattr(rec, "position_lat", None)
        lon = getattr(rec, "position_long", None)
        if _is_valid_gps(lat, lon):
            pos = ET.SubElement(tp, f"{{{NS}}}Position")
            ET.SubElement(pos, f"{{{NS}}}LatitudeDegrees").text = f"{lat:.7f}"
            ET.SubElement(pos, f"{{{NS}}}LongitudeDegrees").text = f"{lon:.7f}"
            points_with_gps += 1

        alt = getattr(rec, "enhanced_altitude", None) or getattr(rec, "altitude", None)
        if alt is not None:
            ET.SubElement(tp, f"{{{NS}}}AltitudeMeters").text = f"{alt:.1f}"

        if rec.distance is not None:
            ET.SubElement(tp, f"{{{NS}}}DistanceMeters").text = f"{rec.distance:.1f}"

        spd = getattr(rec, "enhanced_speed", None) or getattr(rec, "speed", None)
        hr = getattr(rec, "heart_rate", None)
        if hr is not None and hr > 0:
            hr_el = ET.SubElement(tp, f"{{{NS}}}HeartRateBpm")
            ET.SubElement(hr_el, f"{{{NS}}}Value").text = str(int(hr))

    if points_with_gps == 0:
        raise ValueError("无 GPS 轨迹点，TCX 无法生成有效路线")

    xml_str = ET.tostring(tcd, encoding="unicode")
    pretty = minidom.parseString(xml_str).toprettyxml(indent="  ", encoding="UTF-8")
    dst_path.write_bytes(pretty)


def export_gpx(
    records: list[RecordMessage],
    session: SessionMessage,
    dst_path: Path,
    start_ms: int,
) -> None:
    """导出 GPX 1.1（备选格式）。"""
    gpx = ET.Element(
        "gpx",
        version="1.1",
        creator="fix_oppo_fit",
        xmlns="http://www.topografix.com/GPX/1/1",
    )
    trk = ET.SubElement(gpx, "trk")
    ET.SubElement(trk, "name").text = "Cycling"
    ET.SubElement(trk, "type").text = "cycling"
    seg = ET.SubElement(trk, "trkseg")

    points_with_gps = 0
    for rec in records:
        if rec.timestamp is None:
            continue
        lat = getattr(rec, "position_lat", None)
        lon = getattr(rec, "position_long", None)
        if not _is_valid_gps(lat, lon):
            continue
        pt = ET.SubElement(seg, "trkpt", lat=f"{lat:.7f}", lon=f"{lon:.7f}")
        ET.SubElement(pt, "time").text = _iso_z(_ms_to_utc(rec.timestamp))
        alt = getattr(rec, "enhanced_altitude", None) or getattr(rec, "altitude", None)
        if alt is not None:
            ET.SubElement(pt, "ele").text = f"{alt:.1f}"
        hr = getattr(rec, "heart_rate", None)
        if hr is not None and hr > 0:
            ext = ET.SubElement(pt, "extensions")
            ET.SubElement(ext, "hr").text = str(int(hr))
        points_with_gps += 1

    if points_with_gps == 0:
        raise ValueError("无 GPS 轨迹点，GPX 无法生成")

    meta = ET.SubElement(gpx, "metadata")
    ET.SubElement(meta, "time").text = _iso_z(_ms_to_utc(start_ms))

    xml_str = ET.tostring(gpx, encoding="unicode")
    pretty = minidom.parseString(
        f'<?xml version="1.0" encoding="UTF-8"?>\n{xml_str}'
    ).toprettyxml(indent="  ", encoding="UTF-8")
    dst_path.write_bytes(pretty)


def process_file(
    src_path: Path,
    out_stem: Path,
    formats: set[str],
    *,
    single_lap: bool = True,
) -> dict:
    with open(src_path, "rb") as f:
        fit = FitFile.from_bytes(f.read(), check_crc=False)

    file_id, records, laps, session = _collect_messages(fit)
    if not records:
        raise ValueError("未找到 record 轨迹数据")
    if session is None:
        raise ValueError("未找到 session 汇总数据")

    start_ms = records[0].timestamp or session.start_time
    end_ms = records[-1].timestamp or (
        session.start_time + int((session.total_timer_time or 0) * 1000)
    )

    outputs: dict[str, str] = {}
    messages = _build_messages(
        file_id, records, laps, session, single_lap=single_lap
    )

    if "fit" in formats or "all" in formats:
        fit_path = out_stem.with_suffix(".fit")
        _write_garmin_fit(messages, fit_path)
        outputs["fit"] = str(fit_path)

    if "tcx" in formats or "all" in formats:
        tcx_path = out_stem.with_suffix(".tcx")
        export_tcx(records, session, tcx_path, start_ms, end_ms)
        outputs["tcx"] = str(tcx_path)

    if "gpx" in formats or "all" in formats:
        gpx_path = out_stem.with_suffix(".gpx")
        export_gpx(records, session, gpx_path, start_ms)
        outputs["gpx"] = str(gpx_path)

    return {
        "records": len(records),
        "start": _iso_z(_ms_to_utc(start_ms)),
        "end": _iso_z(_ms_to_utc(end_ms)),
        "distance_m": session.total_distance,
        "outputs": outputs,
    }


def _verify_fit(path: Path) -> list[str]:
    issues = []
    data = path.read_bytes()
    hdr_size = data[0]
    if hdr_size != 14:
        issues.append(f"文件头应为 14 字节，当前 {hdr_size}")

    data_size = struct.unpack("<I", data[4:8])[0]
    try:
        FitFile.from_bytes(data, check_crc=True)
    except Exception as e:
        issues.append(f"CRC/解析失败: {e}")

    with open(path, "rb") as f:
        fit = FitFile.from_bytes(f.read(), check_crc=False)
    names = [r.message.name for r in fit.records if hasattr(r.message, "name")]
    if "activity" not in names:
        issues.append("缺少 activity")
    if names.index("record") > names.index("session"):
        issues.append("record 应在 session 之前")
    return issues


def _is_source_fit(path: Path, output_suffix: str) -> bool:
    """跳过已修复的输出文件，避免重复处理。"""
    stem = path.stem
    if stem.endswith(output_suffix):
        return False
    if stem.endswith("_fixed"):
        return False
    return path.suffix.lower() == ".fit"


def _collect_input_paths(
    inputs: list[Path], directory: Path | None, output_suffix: str
) -> list[Path]:
    paths: list[Path] = list(inputs)
    if directory is not None:
        if not directory.is_dir():
            raise SystemExit(f"目录不存在: {directory}")
        paths.extend(sorted(directory.glob("*.fit")))
        paths.extend(sorted(directory.glob("*.FIT")))
    # 去重、过滤输出文件
    seen: set[Path] = set()
    unique: list[Path] = []
    for p in paths:
        if not _is_source_fit(p, output_suffix):
            continue
        key = p.resolve()
        if key not in seen:
            seen.add(key)
            unique.append(p)
    return unique


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="修复 OPPO FIT → iGPSport 可导入格式")
    parser.add_argument(
        "inputs",
        nargs="*",
        type=Path,
        help="一个或多个 .fit 文件；可与 --dir 合用",
    )
    parser.add_argument(
        "--dir",
        type=Path,
        metavar="DIR",
        help="批量处理目录下所有 .fit 文件",
    )
    parser.add_argument(
        "-o", "--output", type=Path, help="输出路径前缀（仅单文件时可用，不含扩展名）"
    )
    parser.add_argument(
        "--format",
        choices=["fit", "tcx", "gpx", "all"],
        default="all",
        help="输出格式，默认 all（FIT+TCX+GPX）。网页导入建议先试 tcx",
    )
    parser.add_argument(
        "--suffix", default="_igps", help="输出文件名后缀（默认 _igps）"
    )
    parser.add_argument(
        "--keep-laps",
        action="store_true",
        help="保留 OPPO 原始多圈数据（默认合并为单圈，兼容性更好）",
    )
    args = parser.parse_args(argv)

    if args.output and (len(args.inputs) > 1 or args.dir):
        parser.error("-o 仅适用于单个输入文件")

    input_paths = _collect_input_paths(args.inputs, args.dir, args.suffix)
    if not input_paths:
        parser.error("请指定至少一个 .fit 文件，或使用 --dir 指定目录")

    formats = {args.format} if args.format != "all" else {"fit", "tcx", "gpx"}
    exit_code = 0
    ok, fail = 0, 0

    print(f"共 {len(input_paths)} 个文件待处理\n")

    for src in input_paths:
        if not src.is_file():
            print(f"跳过: {src}", file=sys.stderr)
            exit_code = 1
            continue

        if args.output:
            out_stem = args.output
        else:
            out_stem = src.with_name(f"{src.stem}{args.suffix}")

        try:
            info = process_file(
                src,
                out_stem,
                formats,
                single_lap=not args.keep_laps,
            )
            print(f"✓ {src.name}")
            print(
                f"  {info['records']} 点 | {info['distance_m']:.0f} m | "
                f"{info['start']} ~ {info['end']}"
            )
            for fmt, path in info["outputs"].items():
                print(f"  → {path}")
                if fmt == "fit":
                    issues = _verify_fit(Path(path))
                    if issues:
                        print(f"    FIT 警告: {'; '.join(issues)}", file=sys.stderr)
            ok += 1
        except Exception as e:
            print(f"✗ {src.name}: {e}", file=sys.stderr)
            fail += 1
            exit_code = 1

    print(f"\n完成：成功 {ok}，失败 {fail}，共 {len(input_paths)}")
    if exit_code == 0 and "tcx" in formats:
        print("建议：iGPSport 网页导入优先试 .tcx，失败再试 .fit 或 .gpx")
    return exit_code


if __name__ == "__main__":
    sys.exit(main())
