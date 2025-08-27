# -*- coding: utf-8 -*-
"""
CSV→GPX→TCX 转换器（修复命名空间前缀错误）
"""

import os
import json
import requests
import logging
import gpxpy
import datetime
from datetime import timezone, timedelta
import pandas as pd
from xml.etree import ElementTree as ET
from xml.dom import minidom
from urllib.parse import urlparse

# ===================== 全局配置（修复命名空间前缀）=====================
logging.basicConfig(
    level=logging.DEBUG,
    format='%(asctime)s - %(levelname)s - %(message)s',
    handlers=[
        logging.FileHandler('tcx_conversion_log.txt', encoding='utf-8'),
        logging.StreamHandler()
    ]
)

# 定义UTC+8时区（东八区，如中国标准时间CST）
CST_TIMEZONE = timezone(timedelta(hours=8))  # 核心修改：UTC+8时区
# TCX格式规范配置（更换扩展前缀为"gpxtpx"，避免"ns3"的保留格式问题）
TCX_NAMESPACE = "http://www.garmin.com/xmlschemas/TrainingCenterDatabase/v2"
TCX_EXT_NAMESPACE = "http://www.garmin.com/xmlschemas/ActivityExtension/v2"
# 修复：注册扩展命名空间时使用非"ns+数字"前缀（如"gpxtpx"，Garmin常用合规前缀）
ET.register_namespace("", TCX_NAMESPACE)  # 默认命名空间（无前缀）
ET.register_namespace("gpxtpx", TCX_EXT_NAMESPACE)  # 扩展命名空间（前缀：gpxtpx）


# ===================== 工具函数（其余不变，仅修改TCX生成中的扩展标签）=====================
def read_csv(file_path: str) -> pd.DataFrame or None:
    try:
        for encoding in ['utf-8-sig', 'gbk', 'latin-1']:
            try:
                df = pd.read_csv(file_path, encoding=encoding)
                logging.debug(f"✅ 用 [{encoding}] 编码读取CSV：{file_path}")
                return df
            except UnicodeDecodeError:
                continue
        raise ValueError(f"❌ 无法解析CSV文件")
    except Exception as e:
        logging.error(f"❌ 读取CSV失败：{str(e)}", exc_info=True)
        return None


def download_gpx(gpx_url: str, save_dir: str = "gpx_files", timeout: int = 15, retries: int = 3) -> str or None:
    try:
        os.makedirs(save_dir, exist_ok=True)
        try:
            parsed_url = urlparse(gpx_url)
            filename = os.path.basename(parsed_url.path)
            if not filename.lower().endswith('.gpx'):
                filename += '.gpx'
            valid_chars = set("abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789._-")
            filename = "".join([c for c in filename if c in valid_chars])
            if len(filename) > 100:
                filename = filename[:80] + '.gpx'
        except Exception as e:
            logging.warning(f"⚠️  提取文件名失败，使用默认名：{str(e)}")
            filename = f"gpx_{int(datetime.datetime.now().timestamp())}.gpx"

        save_path = os.path.join(save_dir, filename)
        if os.path.exists(save_path) and os.path.getsize(save_path) > 100:
            logging.info(f"✅ 有效GPX已存在，跳过下载：{filename}")
            return save_path
        elif os.path.exists(save_path):
            logging.warning(f"⚠️  删除无效GPX：{filename}")
            os.remove(save_path)

        headers = {
            "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36",
            "Accept": "text/xml,application/xml"
        }

        for attempt in range(retries):
            try:
                response = requests.get(gpx_url, timeout=timeout, headers=headers, verify=True)
                response.raise_for_status()
                content_type = response.headers.get('Content-Type', '').lower()
                if not any(kw in content_type for kw in ['xml', 'gpx']) and len(response.content) < 100:
                    raise ValueError(f"响应非GPX/XML（类型：{content_type}）")

                with open(save_path, 'wb') as f:
                    f.write(response.content)
                final_size = os.path.getsize(save_path)
                if final_size < 100:
                    raise ValueError(f"文件过小（{final_size}字节）")

                logging.info(f"✅ 下载GPX成功：{filename}（{final_size}字节）")
                return save_path
            except requests.exceptions.SSLError:
                if attempt < retries - 1:
                    logging.warning(f"⚠️  SSL验证失败，重试跳过验证")
                    response = requests.get(gpx_url, timeout=timeout, headers=headers, verify=False)
                    with open(save_path, 'wb') as f:
                        f.write(response.content)
                    if os.path.getsize(save_path) > 100:
                        return save_path
                else:
                    raise
            except Exception as e:
                if attempt < retries - 1:
                    logging.warning(f"⚠️  重试（{attempt + 1}/{retries}）：{str(e)}")
                    continue
                else:
                    logging.error(f"❌ 下载失败：{str(e)}")
                    return None
    except Exception as e:
        logging.error(f"❌ GPX下载异常：{str(e)}", exc_info=True)
        return None


def normalize_timestamp(dt: datetime.datetime or None) -> str:
    """
    修复：将时间转换为 UTC+8（东八区），格式为 ISO 8601（带时区标识 +08:00）
    :param dt: 原始datetime（可带时区/无时区）
    :return: UTC+8时区的时间字符串（如 2024-10-30T10:00:00+08:00）
    """
    # 1. 处理空时间（用当前UTC+8时间）
    if dt is None:
        dt = datetime.datetime.now(CST_TIMEZONE)
        logging.warning(f"⚠️  时间为空，使用当前UTC+8时间：{dt}")
        return dt.strftime("%Y-%m-%dT%H:%M:%S+08:00")

    # 2. 转换为UTC+8时区
    if dt.tzinfo and dt.tzinfo.utcoffset(dt) is not None:
        # 若输入时间带时区，转换为UTC+8
        dt_cst = dt.astimezone(CST_TIMEZONE)
        logging.debug(f"⏳ 带时区时间 [{dt}] → 转换为UTC+8：{dt_cst}")
    else:
        # 若输入时间无时区，默认视为UTC+8（用户期望的本地时间）
        dt_cst = dt.replace(tzinfo=CST_TIMEZONE)
        logging.warning(f"⏳ 无时区时间 [{dt}] → 视为UTC+8：{dt_cst}")

    # 3. 时间范围校验（避免过早起始时间）
    min_valid_time = datetime.datetime(1970, 1, 1, tzinfo=CST_TIMEZONE)  # UTC+8的1970年起点
    if dt_cst < min_valid_time:
        logging.warning(f"⏳ 时间 [{dt_cst}] 早于1970-01-01 UTC+8，修正为：{min_valid_time}")
        dt_cst = min_valid_time

    # 4. 返回UTC+8格式（ISO 8601，带时区标识 +08:00，TCX支持该格式）
    return dt_cst.strftime("%Y-%m-%dT%H:%M:%S+08:00")

def parse_gpx(gpx_path: str) -> list[dict] or None:
    try:
        if not os.path.exists(gpx_path):
            raise FileNotFoundError(f"GPX不存在：{gpx_path}")
        file_size = os.path.getsize(gpx_path)
        if file_size < 100:
            raise ValueError(f"GPX过小（{file_size}字节）")

        try:
            with open(gpx_path, 'r', encoding='utf-8') as f:
                gpx = gpxpy.parse(f)
        except UnicodeDecodeError:
            with open(gpx_path, 'r', encoding='gbk') as f:
                gpx = gpxpy.parse(f)

        track_points = []
        track_count = 0
        segment_count = 0
        for track in gpx.tracks:
            track_count += 1
            for segment in track.segments:
                segment_count += 1
                for point in segment.points:
                    if not (-90.0 <= point.latitude <= 90.0) or not (-180.0 <= point.longitude <= 180.0):
                        logging.warning(f"⚠️  无效经纬度：{point.latitude:.6f},{point.longitude:.6f}")
                        continue

                    tcx_point = {
                        "time": normalize_timestamp(point.time),
                        "latitude": round(point.latitude, 6),
                        "longitude": round(point.longitude, 6),
                        "altitude": round(point.elevation, 1) if point.elevation is not None else 0.0
                    }

                    if point.extensions:
                        for ext in point.extensions:
                            tag_local = ext.tag.split('}')[-1] if '}' in ext.tag else ext.tag
                            if tag_local == "TrackPointExtension":
                                for child in ext:
                                    child_local = child.tag.split('}')[-1] if '}' in child.tag else child.tag
                                    if child_local in ["hr", "HeartRateBpm"] and child.text:
                                        if child.text.strip().isdigit():
                                            tcx_point["heart_rate"] = int(child.text.strip())
                                    elif child_local in ["speed", "Speed"] and child.text:
                                        try:
                                            speed_kmh = float(child.text.strip())
                                            tcx_point["speed"] = round(speed_kmh * 1000 / 3600, 2)
                                        except ValueError:
                                            logging.debug(f"⚠️  无效速度：{child.text}")
                            elif "hr" in tag_local.lower() and ext.text:
                                if ext.text.strip().isdigit():
                                    tcx_point["heart_rate"] = int(ext.text.strip())
                            elif "speed" in tag_local.lower() and ext.text:
                                try:
                                    speed_kmh = float(ext.text.strip())
                                    tcx_point["speed"] = round(speed_kmh * 1000 / 3600, 2)
                                except ValueError:
                                    logging.debug(f"⚠️  无效速度：{ext.text}")

                    track_points.append(tcx_point)

        if len(track_points) < 5:
            raise ValueError(f"有效点过少（{len(track_points)}个，需≥5个）")
        logging.info(f"✅ 解析GPX成功：{len(track_points)}个点（轨迹数：{track_count}，段数：{segment_count}）")
        return track_points
    except Exception as e:
        logging.error(f"❌ 解析GPX失败：{str(e)}", exc_info=True)
        return None


def create_tcx_file(track_points: list[dict], summary_data: dict, output_path: str) -> bool:
    try:
        if not track_points or len(track_points) < 5:
            raise ValueError(f"无效轨迹点（{len(track_points)}个）")
        if not output_path.lower().endswith('.tcx'):
            output_path += '.tcx'
            logging.warning(f"⚠️  补充TCX后缀：{output_path}")
        print(summary_data)

        # 活动基础信息
        activity_type = "Biking"
        start_time = track_points[0]["time"]
        print(start_time)
        end_time = track_points[-1]["time"]
        total_distance = float(summary_data.get("distance", 0))
        total_duration = float(summary_data.get("duration"))
        avg_speed = float(summary_data.get("avg_speed", 0))
        max_speed = float(summary_data.get("max_speed", 0))
        avg_heart_rate = max(60, int(summary_data.get("avg_hrm", 0)))

        max_heart_rate = max(60, int(summary_data.get("max_hrm", 0)))
        total_ascent = max(0, int(summary_data.get("rise_height", 0)))
        total_calories = max(50, int(summary_data.get("calories", 0)))

        # 构建TCX XML（修复扩展前缀：用"gpxtpx"替代"ns3"）
        root = ET.Element(f"{{{TCX_NAMESPACE}}}TrainingCenterDatabase")
        activities = ET.SubElement(root, f"{{{TCX_NAMESPACE}}}Activities")
        activity = ET.SubElement(activities, f"{{{TCX_NAMESPACE}}}Activity")
        activity.set("Sport", activity_type)

        # 活动ID
        activity_id = ET.SubElement(activity, f"{{{TCX_NAMESPACE}}}Id")
        activity_id.text = start_time

        # 圈信息
        lap = ET.SubElement(activity, f"{{{TCX_NAMESPACE}}}Lap")
        lap.set("StartTime", start_time)
        ET.SubElement(lap, f"{{{TCX_NAMESPACE}}}TotalTimeSeconds").text = str(round(total_duration, 1))
        ET.SubElement(lap, f"{{{TCX_NAMESPACE}}}DistanceMeters").text = str(round(total_distance, 1))
        ET.SubElement(lap, f"{{{TCX_NAMESPACE}}}Calories").text = str(total_calories)

        # 心率统计
        avg_hr_node = ET.SubElement(lap, f"{{{TCX_NAMESPACE}}}AverageHeartRateBpm")
        ET.SubElement(avg_hr_node, f"{{{TCX_NAMESPACE}}}Value").text = str(avg_heart_rate)
        max_hr_node = ET.SubElement(lap, f"{{{TCX_NAMESPACE}}}MaximumHeartRateBpm")
        ET.SubElement(max_hr_node, f"{{{TCX_NAMESPACE}}}Value").text = str(max_heart_rate)

        # 速度统计
        ET.SubElement(lap, f"{{{TCX_NAMESPACE}}}AverageSpeed").text = str(round(avg_speed, 2))
        ET.SubElement(lap, f"{{{TCX_NAMESPACE}}}MaximumSpeed").text = str(round(max_speed, 2))

        # 海拔统计
        ET.SubElement(lap, f"{{{TCX_NAMESPACE}}}TotalAscentMeters").text = str(total_ascent)

        # 轨迹容器
        track = ET.SubElement(lap, f"{{{TCX_NAMESPACE}}}Track")

        # 添加轨迹点（修复扩展标签前缀）
        for point in track_points:
            trackpoint = ET.SubElement(track, f"{{{TCX_NAMESPACE}}}Trackpoint")
            ET.SubElement(trackpoint, f"{{{TCX_NAMESPACE}}}Time").text = point["time"]

            # 经纬度
            position = ET.SubElement(trackpoint, f"{{{TCX_NAMESPACE}}}Position")
            ET.SubElement(position, f"{{{TCX_NAMESPACE}}}LatitudeDegrees").text = str(point["latitude"])
            ET.SubElement(position, f"{{{TCX_NAMESPACE}}}LongitudeDegrees").text = str(point["longitude"])

            # 海拔
            ET.SubElement(trackpoint, f"{{{TCX_NAMESPACE}}}AltitudeMeters").text = str(point["altitude"])

            # 心率
            if "heart_rate" in point and point["heart_rate"] > 0:
                hr_node = ET.SubElement(trackpoint, f"{{{TCX_NAMESPACE}}}HeartRateBpm")
                ET.SubElement(hr_node, f"{{{TCX_NAMESPACE}}}Value").text = str(point["heart_rate"])

            # 修复：扩展速度标签（用注册的"gpxtpx"前缀，而非"ns3"）
            if "speed" in point and point["speed"] > 0:
                ext = ET.SubElement(trackpoint, f"{{{TCX_NAMESPACE}}}Extensions")
                # 方式1：直接用命名空间URI（推荐，避免前缀依赖）
                ET.SubElement(ext, f"{{{TCX_EXT_NAMESPACE}}}Speed").text = str(point["speed"])
                # 方式2：用前缀（需确保注册正确，二选一即可）
                # ET.SubElement(ext, "gpxtpx:Speed").text = str(point["speed"])

        # 格式化XML
        xml_string = ET.tostring(root, encoding="utf-8")
        dom = minidom.parseString(xml_string)
        formatted_xml = dom.toprettyxml(indent="    ", encoding="utf-8").decode("utf-8")
        formatted_xml = formatted_xml.replace(
            '<?xml version="1.0" ?>',
            '<?xml version="1.0" encoding="UTF-8"?>'
        ).strip()
        formatted_xml = "\n".join([line for line in formatted_xml.splitlines() if line.strip()])

        # 保存文件
        os.makedirs(os.path.dirname(output_path), exist_ok=True)
        with open(output_path, 'w', encoding="utf-8") as f:
            f.write(formatted_xml)

        # 验证有效性
        final_size = os.path.getsize(output_path)
        if final_size < 500:
            raise ValueError(f"TCX过小（{final_size}字节）")
        logging.info(f"✅ TCX生成成功：{output_path}（{final_size}字节）")
        return True
    except Exception as e:
        logging.error(f"❌ 生成TCX失败：{str(e)}", exc_info=True)
        if os.path.exists(output_path) and os.path.getsize(output_path) < 500:
            os.remove(output_path)
            logging.debug(f"🗑️  清理无效TCX：{output_path}")
        return False


# ===================== 主流程（无修改）=====================
def process_all_activities(record_csv: str, track_csv: str, output_dir: str = "tcx_files") -> None:
    try:
        logging.info("=" * 50)
        logging.info("📋 启动CSV→GPX→TCX转换")
        logging.info("=" * 50)

        # 读取CSV
        record_df = read_csv(record_csv)
        track_df = read_csv(track_csv)
        if record_df is None or track_df is None:
            raise ValueError("❌ 无法读取CSV，终止")

        # 合并数据
        merged = pd.merge(record_df, track_df, on="Time", how="inner")
        merged = merged.dropna(subset=["Time", "Value", "GPX"])
        merged = merged[merged["GPX"].str.startswith(('http', 'https'), na=False)]
        merged["Time"] = pd.to_numeric(merged["Time"], errors='coerce').fillna(0).astype(int)
        merged = merged[merged["Time"] > 0]

        merged = merged[merged["Category"].str.strip() == "outdoor_riding"]
        # （若需要不区分大小写，用：merged = merged[merged["Category"].str.strip().lower() == "outdoor_riding"]）

        if len(merged) == 0:
            raise ValueError("❌ 无有效记录")
        logging.info(f"📊 合并完成：{len(merged)}条记录")

        # 处理每条记录
        success_count = 0
        for idx, row in merged.iterrows():
            try:
                time_id = row["Time"]
                logging.info(f"\n{'-' * 50}")
                logging.info(f"🔄 处理第{idx + 1}/{len(merged)}条（Time={time_id}）")
                logging.info(f"{'-' * 50}")

                # 解析摘要JSON
                summary_data = json.loads(row["Value"])
                logging.debug(f"📄 摘要：{json.dumps(summary_data, ensure_ascii=False)[:200]}...")

                # 下载+解析GPX
                gpx_file = download_gpx(row["GPX"])
                if not gpx_file:
                    continue
                track_points = parse_gpx(gpx_file)
                if not track_points:
                    continue

                # 生成TCX
                tcx_path = os.path.join(output_dir, f"ride_{time_id}.tcx")
                if create_tcx_file(track_points, summary_data, tcx_path):
                    success_count += 1

                break

            except Exception as e:
                logging.error(f"❌ 处理失败：{str(e)}", exc_info=True)
                continue

        # 统计结果
        logging.info("\n" + "=" * 50)
        logging.info(f"📊 处理完成：成功{success_count}条 / 失败{len(merged) - success_count}条")
        logging.info("=" * 50)
    except Exception as e:
        logging.error(f"❌ 主流程失败：{str(e)}", exc_info=True)


if __name__ == "__main__":
    # 配置文件路径（根据实际情况修改）
    RECORD_CSV = "sport_record.csv"
    TRACK_CSV = "sport_track_data.csv"
    TCX_OUTPUT_DIR = "tcx_files"

    process_all_activities(RECORD_CSV, TRACK_CSV, TCX_OUTPUT_DIR)