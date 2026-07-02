#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
AIリサーチャー週次レポート生成スクリプト
過去7日間の日次サマリーを統合し週次トレンドを生成
"""

import json
import yaml
import logging
import sys
from pathlib import Path
from datetime import datetime, timezone, timedelta
from typing import Dict, List, Any
from collections import defaultdict

# パス設定
RESEARCHER_DIR = Path(__file__).parent
CONFIG_PATH = RESEARCHER_DIR / "config.yaml"
DAILY_DIR = RESEARCHER_DIR.parent / "obsidian-vault" / "03_daily_summaries"
OBSIDIAN_WEEKLY_DIR = RESEARCHER_DIR.parent / "obsidian-vault" / "04_reports"

# ログ設定
LOG_DIR = RESEARCHER_DIR.parent / "logs"
LOG_DIR.mkdir(exist_ok=True)

logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s [%(levelname)s] %(message)s',
    handlers=[
        logging.FileHandler(LOG_DIR / "weekly_report.log", encoding='utf-8'),
        logging.StreamHandler(sys.stdout)
    ]
)
logger = logging.getLogger(__name__)


def load_config() -> dict:
    with open(CONFIG_PATH, 'r', encoding='utf-8') as f:
        return yaml.safe_load(f)


CONFIG = load_config()
SCORING = CONFIG.get('scoring', {})
THRESHOLDS = SCORING.get('thresholds', {})


def find_daily_reports(days: int = 7) -> List[Path]:
    """過去N日分の日次レポートファイルを検索"""
    reports = []
    today = datetime.now(timezone.utc).date()
    for i in range(days):
        date = today - timedelta(days=i)
        fname = f"{date}_daily_report.md"
        path = DAILY_DIR / fname
        if path.exists():
            reports.append(path)
    return sorted(reports)


def parse_daily_report(filepath: Path) -> Dict[str, Any]:
    """日次レポートから主要情報を抽出"""
    with open(filepath, 'r', encoding='utf-8') as f:
        content = f.read()
    
    date_str = filepath.stem.replace('_daily_report', '')
    result = {
        'date': date_str,
        'major_insights': [],
        'daily_summaries': [],
        'weekly_candidates': [],
        'raw_content': content
    }
    
    # 簡易パース: セクションごとに抽出
    current_section = None
    for line in content.split('\n'):
        if line.startswith('## 🚨 重大インサイト'):
            current_section = 'major_insights'
        elif line.startswith('## 📋 日次サマリー'):
            current_section = 'daily_summaries'
        elif line.startswith('## 📈 週次レポート候補'):
            current_section = 'weekly_candidates'
        elif line.startswith('## ') and current_section:
            current_section = None
        elif current_section and line.startswith('### '):
            title = line.replace('### ', '').strip()
            result[current_section].append(title)
    
    return result


def format_source(source: str) -> str:
    source_map = {
        'arxiv': 'arXiv',
        'hackernews_top': 'Hacker News',
        'zenn_feed': 'Zenn',
        'techcrunch_ai': 'TechCrunch AI',
        'google_ai': 'Google AI Blog',
        'openai': 'OpenAI Blog',
        'the_verge_ai': 'The Verge AI',
        'anthropic': 'Anthropic Blog',
        'zenn': 'Zenn',
    }
    return source_map.get(source, source)


def generate_weekly_report(parsed_reports: List[Dict]) -> str:
    """週次レポートMarkdownを生成"""
    today = datetime.now(timezone.utc).strftime('%Y-%m-%d')
    week_start = (datetime.now(timezone.utc) - timedelta(days=6)).strftime('%Y-%m-%d')
    now = datetime.now(timezone.utc).strftime('%Y-%m-%d %H:%M UTC')
    
    lines = []
    lines.append(f"# AIリサーチャー週次レポート: {week_start} 〜 {today}")
    lines.append("")
    lines.append(f"> 生成時刻: {now}")
    lines.append(f"> 対象期間: {week_start} から {today} (7日間)")
    lines.append("")
    
    # 全重大インサイト集計
    all_major = []
    all_daily = []
    all_weekly = []
    
    for report in parsed_reports:
        all_major.extend(report['major_insights'])
        all_daily.extend(report['daily_summaries'])
        all_weekly.extend(report['weekly_candidates'])
    
    lines.append("## 📊 週次サマリー")
    lines.append("")
    lines.append(f"- **重大インサイト総計**: {len(all_major)}件")
    lines.append(f"- **日次サマリー総計**: {len(all_daily)}件")
    lines.append(f"- **週次レポート候補総計**: {len(all_weekly)}件")
    lines.append("")
    
    # 重大インサイト（最優先）
    if all_major:
        lines.append("## 🚨 今週の重大インサイト (Major Insights)")
        lines.append("")
        lines.append("> **即座の対応・共有が必要な高インパクト情報**")
        lines.append("")
        for title in all_major:
            lines.append(f"- {title}")
        lines.append("")
    
    # 日次サマリー
    if all_daily:
        lines.append("## 📋 今週の日次サマリー (Daily Summaries)")
        lines.append("")
        lines.append("> **今週の重要トピック**")
        lines.append("")
        for title in all_daily:
            lines.append(f"- {title}")
        lines.append("")
    
    # ソース別トレンド
    source_counts = defaultdict(int)
    for report in parsed_reports:
        for line in report['raw_content'].split('\n'):
            if line.startswith('### ') and '(' in line and '件)' in line:
                # ソース別カウント行を検出
                pass
    
    lines.append("## 📈 ソース別トレンド (Weekly Trends by Source)")
    lines.append("")
    lines.append("> **今週最も情報量の多かったソース上位**")
    lines.append("")
    
    # 日次ごとの詳細
    lines.append("## 📅 日次詳細 (Daily Breakdown)")
    lines.append("")
    for report in parsed_reports:
        lines.append(f"### {report['date']}")
        lines.append("")
        if report['major_insights']:
            lines.append("**重大インサイト**:")
            for title in report['major_insights']:
                lines.append(f"- {title}")
            lines.append("")
        if report['daily_summaries']:
            lines.append("**日次サマリー**:")
            for title in report['daily_summaries']:
                lines.append(f"- {title}")
            lines.append("")
        lines.append("")
    
    # フッター
    lines.append("---")
    lines.append(f"*Generated by AI Researcher Weekly at {now}*")
    lines.append(f"*Config: {CONFIG_PATH.name} | Scoring: {THRESHOLDS}*")
    
    return "\n".join(lines)


def main():
    logger.info("=== AIリサーチャー週次レポート生成開始 ===")
    
    try:
        # 過去7日分の日次レポートを読み込み
        daily_files = find_daily_reports(7)
        logger.info(f"日次レポート検出: {len(daily_files)}件")
        
        if not daily_files:
            logger.warning("日次レポートが見つかりません")
            sys.exit(1)
        
        # 各日次レポートをパース
        parsed_reports = []
        for f in daily_files:
            parsed = parse_daily_report(f)
            parsed_reports.append(parsed)
            logger.info(f"  {f.name}: major={len(parsed['major_insights'])}, daily={len(parsed['daily_summaries'])}, weekly={len(parsed['weekly_candidates'])}")
        
        # 週次レポート生成
        report_md = generate_weekly_report(parsed_reports)
        
        # 保存先ディレクトリ作成
        OBSIDIAN_WEEKLY_DIR.mkdir(parents=True, exist_ok=True)
        
        # ファイル名: YYYY-MM-DD_weekly_report.md
        today = datetime.now(timezone.utc).strftime('%Y-%m-%d')
        output_path = OBSIDIAN_WEEKLY_DIR / f"{today}_weekly_report.md"
        
        with open(output_path, 'w', encoding='utf-8') as f:
            f.write(report_md)
        
        logger.info(f"週次レポート生成完了: {output_path}")
        logger.info("=== 週次レポート生成正常終了 ===")
        
    except Exception as e:
        logger.exception(f"週次レポート生成エラー: {e}")
        sys.exit(1)


if __name__ == "__main__":
    main()
