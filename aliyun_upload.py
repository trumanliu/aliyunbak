#!/usr/bin/env python3
"""
阿里云盘文件夹上传工具
使用aligo库将本地目录下的日期时间格式文件夹上传到阿里云盘
扫描指定目录下所有日期文件夹(如2025081916)，按时间顺序依次上传
"""

import os
import re
import sys
import time
import logging
from pathlib import Path
from typing import List, Optional
from datetime import datetime

try:
    from aligo import Aligo, BaseFile
except ImportError:
    print("请先安装aligo库: pip install --upgrade aligo")
    sys.exit(1)


class AliYunUploader:
    """阿里云盘上传器"""
    
    def __init__(self, log_level: str = "INFO"):
        """初始化上传器"""
        # 配置日志
        logging.basicConfig(
            level=getattr(logging, log_level.upper()),
            format='%(asctime)s - %(levelname)s - %(message)s',
            handlers=[
                logging.FileHandler('aliyun_upload.log', encoding='utf-8'),
                logging.StreamHandler(sys.stdout)
            ]
        )
        self.logger = logging.getLogger(__name__)
        
        # 初始化阿里云盘客户端
        try:
            self.ali = Aligo()
            self.logger.info("阿里云盘客户端初始化成功")
        except Exception as e:
            self.logger.error(f"阿里云盘客户端初始化失败: {e}")
            raise
    
    def validate_date_folder(self, folder_name: str) -> bool:
        """
        验证文件夹名称是否符合日期格式 YYYYMMDDHH
        
        Args:
            folder_name: 文件夹名称
            
        Returns:
            bool: 是否符合格式
        """
        pattern = r'^20\d{8}$'  # 匹配20YYMMDDHH格式
        if not re.match(pattern, folder_name):
            return False
        
        try:
            # 验证日期是否有效
            year = int(folder_name[:4])
            month = int(folder_name[4:6])
            day = int(folder_name[6:8])
            hour = int(folder_name[8:10])
            
            datetime(year, month, day, hour)
            return True
        except ValueError:
            return False
    
    def scan_date_folders(self, base_path: str) -> List[str]:
        """
        扫描指定目录下所有符合日期格式的文件夹
        
        Args:
            base_path: 基础目录路径
            
        Returns:
            List[str]: 按日期排序的文件夹路径列表
        """
        if not os.path.exists(base_path):
            raise FileNotFoundError(f"目录不存在: {base_path}")
        
        if not os.path.isdir(base_path):
            raise NotADirectoryError(f"路径不是目录: {base_path}")
        
        date_folders = []
        
        # 扫描目录下所有子目录
        for item in os.listdir(base_path):
            item_path = os.path.join(base_path, item)
            if os.path.isdir(item_path) and self.validate_date_folder(item):
                date_folders.append(item_path)
        
        # 按文件夹名称（日期时间）排序
        date_folders.sort(key=lambda x: os.path.basename(x))
        
        return date_folders
    
    def get_local_files(self, local_path: str) -> List[str]:
        """
        获取本地目录下所有文件
        
        Args:
            local_path: 本地目录路径
            
        Returns:
            List[str]: 文件路径列表
        """
        if not os.path.exists(local_path):
            raise FileNotFoundError(f"目录不存在: {local_path}")
        
        if not os.path.isdir(local_path):
            raise NotADirectoryError(f"路径不是目录: {local_path}")
        
        files = []
        for file_path in Path(local_path).rglob('*'):
            if file_path.is_file():
                files.append(str(file_path))
        
        return sorted(files)
    
    def create_remote_folder(self, folder_name: str, parent_file_id: str = "root") -> Optional[BaseFile]:
        """
        在阿里云盘创建文件夹
        
        Args:
            folder_name: 文件夹名称
            parent_file_id: 父文件夹ID，默认为根目录
            
        Returns:
            BaseFile: 创建的文件夹对象，失败返回None
        """
        try:
            # 检查文件夹是否已存在
            existing_folder = self.ali.get_file_by_path(f"/{folder_name}")
            if existing_folder:
                self.logger.info(f"远程文件夹已存在: {folder_name}")
                return existing_folder
            
            # 创建文件夹
            folder = self.ali.create_folder(folder_name, parent_file_id)
            self.logger.info(f"创建远程文件夹成功: {folder_name}")
            return folder
        except Exception as e:
            self.logger.error(f"创建远程文件夹失败: {e}")
            return None
    
    def upload_file(self, local_file_path: str, remote_folder: BaseFile) -> bool:
        """
        上传单个文件
        
        Args:
            local_file_path: 本地文件路径
            remote_folder: 远程文件夹对象
            
        Returns:
            bool: 上传是否成功
        """
        try:
            file_name = os.path.basename(local_file_path)
            file_size = os.path.getsize(local_file_path)
            
            self.logger.info(f"开始上传文件: {file_name} ({file_size} bytes)")
            
            # 检查文件是否已存在
            existing_files = self.ali.get_file_list(remote_folder.file_id)
            for existing_file in existing_files:
                if existing_file.name == file_name and existing_file.size == file_size:
                    self.logger.info(f"文件已存在，跳过: {file_name}")
                    return True
            
            # 上传文件
            result = self.ali.upload_file(local_file_path, remote_folder.file_id)
            
            if result:
                self.logger.info(f"文件上传成功: {file_name}")
                return True
            else:
                self.logger.error(f"文件上传失败: {file_name}")
                return False
                
        except Exception as e:
            self.logger.error(f"上传文件异常: {local_file_path}, 错误: {e}")
            return False
    
    def upload_date_folder(self, local_path: str, max_retries: int = 3) -> bool:
        """
        上传单个日期格式文件夹到阿里云盘
        
        Args:
            local_path: 本地文件夹路径
            max_retries: 最大重试次数
            
        Returns:
            bool: 上传是否成功
        """
        local_path = os.path.abspath(local_path)
        folder_name = os.path.basename(local_path)
        
        # 验证文件夹名称格式
        if not self.validate_date_folder(folder_name):
            self.logger.error(f"文件夹名称格式不正确: {folder_name}，应为YYYYMMDDHH格式")
            return False
        
        self.logger.info(f"开始上传文件夹: {local_path}")
        
        try:
            # 获取本地文件列表
            local_files = self.get_local_files(local_path)
            if not local_files:
                self.logger.warning(f"文件夹为空: {local_path}")
                return False
            
            self.logger.info(f"发现 {len(local_files)} 个文件")
            
            # 创建远程文件夹
            remote_folder = self.create_remote_folder(folder_name)
            if not remote_folder:
                return False
            
            # 上传文件
            success_count = 0
            failed_files = []
            
            for i, file_path in enumerate(local_files, 1):
                self.logger.info(f"上传进度: {i}/{len(local_files)}")
                
                retry_count = 0
                while retry_count < max_retries:
                    if self.upload_file(file_path, remote_folder):
                        success_count += 1
                        break
                    else:
                        retry_count += 1
                        if retry_count < max_retries:
                            self.logger.warning(f"重试上传文件: {os.path.basename(file_path)} ({retry_count}/{max_retries})")
                            time.sleep(2)  # 等待2秒后重试
                        else:
                            failed_files.append(file_path)
                            self.logger.error(f"文件上传失败，已达最大重试次数: {os.path.basename(file_path)}")
            
            # 输出上传结果
            self.logger.info(f"上传完成! 成功: {success_count}/{len(local_files)}")
            if failed_files:
                self.logger.error(f"上传失败的文件: {[os.path.basename(f) for f in failed_files]}")
                return False
            
            return True
            
        except Exception as e:
            self.logger.error(f"上传文件夹异常: {e}")
            return False
    
    def upload_all_date_folders(self, base_path: str, max_retries: int = 3) -> bool:
        """
        扫描并上传指定目录下所有日期文件夹
        
        Args:
            base_path: 包含多个日期文件夹的父目录
            max_retries: 最大重试次数
            
        Returns:
            bool: 是否全部上传成功
        """
        try:
            # 扫描所有日期文件夹
            date_folders = self.scan_date_folders(base_path)
            
            if not date_folders:
                self.logger.warning(f"未找到符合日期格式的文件夹: {base_path}")
                return False
            
            self.logger.info(f"发现 {len(date_folders)} 个日期文件夹，按时间顺序上传")
            
            # 显示要上传的文件夹列表
            for i, folder_path in enumerate(date_folders, 1):
                folder_name = os.path.basename(folder_path)
                self.logger.info(f"  {i}. {folder_name}")
            
            # 按顺序上传每个文件夹
            total_success = 0
            total_failed = 0
            
            for i, folder_path in enumerate(date_folders, 1):
                folder_name = os.path.basename(folder_path)
                self.logger.info(f"\n{'='*60}")
                self.logger.info(f"📁 开始上传文件夹 [{i}/{len(date_folders)}]: {folder_name}")
                self.logger.info(f"{'='*60}")
                
                try:
                    success = self.upload_date_folder(folder_path, max_retries)
                    if success:
                        total_success += 1
                        self.logger.info(f"✅ 文件夹 {folder_name} 上传成功")
                    else:
                        total_failed += 1
                        self.logger.error(f"❌ 文件夹 {folder_name} 上传失败")
                        
                except Exception as e:
                    total_failed += 1
                    self.logger.error(f"💥 文件夹 {folder_name} 上传异常: {e}")
                
                # 文件夹间短暂休息
                if i < len(date_folders):
                    self.logger.info("⏳ 休息5秒后继续下一个文件夹...")
                    time.sleep(5)
            
            # 输出总体结果
            self.logger.info(f"\n{'='*60}")
            self.logger.info(f"📊 所有文件夹上传完成! 成功: {total_success}, 失败: {total_failed}, 总计: {len(date_folders)}")
            self.logger.info(f"{'='*60}")
            
            return total_failed == 0
            
        except Exception as e:
            self.logger.error(f"上传过程异常: {e}")
            return False




def main():
    """主函数"""
    if len(sys.argv) != 2:
        print("使用方法:")
        print("  python aliyun_upload.py <父目录路径>")
        print("")
        print("说明:")
        print("  <父目录路径>    : 包含多个日期文件夹的目录路径")
        print("                   程序会自动扫描其中符合YYYYMMDDHH格式的子文件夹")
        print("                   并按时间顺序依次上传")
        print("")
        print("示例:")
        print("  python aliyun_upload.py /path/to/video_data")
        print("  python aliyun_upload.py ./recordings")
        print("  python aliyun_upload.py .")
        sys.exit(1)
    
    target_path = sys.argv[1]
    
    try:
        uploader = AliYunUploader()
        
        print(f"🚀 扫描并上传 {target_path} 下的所有日期文件夹")
        success = uploader.upload_all_date_folders(target_path)
        
        if success:
            print("\n🎉 所有文件夹上传成功!")
        else:
            print("\n⚠️ 部分或全部文件夹上传失败!")
            sys.exit(1)
            
    except KeyboardInterrupt:
        print("\n⚠️ 用户中断上传")
        sys.exit(1)
    except Exception as e:
        print(f"\n💥 程序异常: {e}")
        sys.exit(1)


if __name__ == "__main__":
    main()