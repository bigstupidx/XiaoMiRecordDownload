import pandas as pd
import requests
import os
import argparse
from urllib.parse import urlparse
import time
import logging
from tqdm import tqdm  # 用于显示进度条

def setup_logging():
    """设置日志配置，同时输出到文件和控制台"""
    logging.basicConfig(
        level=logging.INFO,
        format='%(asctime)s - %(levelname)s - %(message)s',
        handlers=[
            logging.FileHandler('gpx_download_log.txt'),
            logging.StreamHandler()
        ]
    )

def get_filename_from_url(url):
    """从URL中提取文件名"""
    parsed_url = urlparse(url)
    filename = os.path.basename(parsed_url.path)
    
    # 确保文件名有效且以.gpx结尾
    if not filename:
        # 生成一个唯一文件名
        filename = f"gpx_{int(time.time())}.gpx"
    elif not filename.lower().endswith('.gpx'):
        filename += '.gpx'
        
    return filename

def download_gpx_file(url, save_dir, timeout=15, retries=3):
    """
    下载单个GPX文件
    
    Args:
        url: GPX文件的URL
        save_dir: 保存目录
        timeout: 超时时间(秒)
        retries: 失败重试次数
        
    Returns:
        成功返回True，失败返回False
    """
    try:
        filename = get_filename_from_url(url)
        save_path = os.path.join(save_dir, filename)
        
        # 检查文件是否已存在
        if os.path.exists(save_path):
            logging.info(f"文件已存在，跳过: {filename}")
            return True
        
        # 多次尝试下载
        for attempt in range(retries):
            try:
                response = requests.get(url, timeout=timeout, stream=True)
                response.raise_for_status()  # 检查HTTP错误状态
                
                # 保存文件
                with open(save_path, 'wb') as f:
                    for chunk in response.iter_content(chunk_size=8192):
                        if chunk:  # 过滤空块
                            f.write(chunk)
                
                logging.debug(f"下载成功: {filename}")
                return True
                
            except Exception as e:
                if attempt < retries - 1:
                    logging.warning(f"下载失败，将重试({attempt+1}/{retries}): {str(e)}")
                    time.sleep(2)  # 等待2秒后重试
                else:
                    logging.error(f"下载失败(已达最大重试次数): {url} - {str(e)}")
                    return False
                    
    except Exception as e:
        logging.error(f"处理URL时出错: {url} - {str(e)}")
        return False

def batch_download_from_csv(csv_path, output_dir, gpx_column='GPX'):
    """
    从CSV文件批量下载GPX文件
    
    Args:
        csv_path: CSV文件路径
        output_dir: 下载文件保存目录
        gpx_column: 包含GPX URL的列名
    """
    # 创建保存目录
    os.makedirs(output_dir, exist_ok=True)
    
    # 读取CSV文件
    try:
        # 尝试不同编码读取CSV
        try:
            df = pd.read_csv(csv_path, encoding='utf-8-sig')
        except UnicodeDecodeError:
            df = pd.read_csv(csv_path, encoding='gbk')
        
        # 检查是否存在指定的GPX列
        if gpx_column not in df.columns:
            logging.error(f"CSV文件中未找到名为 '{gpx_column}' 的列")
            return
        
        # 提取并去重GPX URL
        gpx_urls = df[gpx_column].dropna().unique()
        total_urls = len(gpx_urls)
        
        if total_urls == 0:
            logging.info("没有找到可下载的GPX URL")
            return
        
        logging.info(f"找到 {total_urls} 个GPX文件URL，开始下载...")
        
        # 批量下载并显示进度
        success_count = 0
        for url in tqdm(gpx_urls, desc="下载进度"):
            if download_gpx_file(url, output_dir):
                success_count += 1
            # 控制请求频率，避免过于频繁
            time.sleep(0.5)
        
        logging.info(f"下载完成 - 成功: {success_count}/{total_urls}")
        logging.info(f"文件保存目录: {os.path.abspath(output_dir)}")
        
    except Exception as e:
        logging.error(f"处理CSV文件时出错: {str(e)}")

if __name__ == "__main__":
    # 设置日志
    setup_logging()
    
    # 解析命令行参数
    parser = argparse.ArgumentParser(description='从CSV文件批量下载GPX文件')
    parser.add_argument('--csv', required=True, help='包含GPX URL的CSV文件路径')
    parser.add_argument('--output', required=True, help='GPX文件保存目录')
    parser.add_argument('--column', default='GPX', help='CSV中包含GPX URL的列名，默认是"GPX"')
    
    args = parser.parse_args()
    
    # 执行批量下载
    batch_download_from_csv(
        csv_path=args.csv,
        output_dir=args.output,
        gpx_column=args.column
    )
