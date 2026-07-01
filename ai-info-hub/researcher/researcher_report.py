#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
AIリサーチャー日次レポート生成スクリプト
スコアリング済みエントリからObsidian用日次サマリーMarkdownを生成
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
SCORED_PATH = RESEARCHER_DIR / "researcher_scored.jsonl"
SUMMARY_PATH = RESEARCHER_DIR / "score_summary.json"
OBSIDIAN_DAILY_DIR = RESEARCHER_DIR.parent / "obsidian-vault" / "03_daily_summaries"

# ログ設定
LOG_DIR = RESEARCHER_DIR.parent / "logs"
LOG_DIR.mkdir(exist_ok=True)

logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s [%(levelname)s] %(message)s',
    handlers=[
        logging.FileHandler(LOG_DIR / "report.log", encoding='utf-8'),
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
CATEGORIES = THRESHOLDS.get('categories', {})


def load_scored_entries() -> List[Dict]:
    """スコアリング済みエントリを読み込む"""
    entries = []
    if SCORED_PATH.exists():
        with open(SCORED_PATH, 'r', encoding='utf-8') as f:
            for line in f:
                try:
                    entries.append(json.loads(line.strip()))
                except json.JSONDecodeError:
                    continue
    return entries


def load_summary() -> Dict:
    """サマリー情報を読み込む"""
    if SUMMARY_PATH.exists():
        with open(SUMMARY_PATH, 'r', encoding='utf-8') as f:
            return json.load(f)
    return {}


def load_original_entries() -> List[Dict]:
    """元のエントリ（タイトル、URL、要約、ソース、公開日）を読み込む"""
    entries = []
    entries_path = RESEARCHER_DIR / "researcher_entries.jsonl"
    if entries_path.exists():
        with open(entries_path, 'r', encoding='utf-8') as f:
            for line in f:
                try:
                    entries.append(json.loads(line.strip()))
                except json.JSONDecodeError:
                    continue
    return entries


def categorize_entry(entry: Dict, scored_entry: Dict) -> str:
    """エントリを分類"""
    classification = scored_entry.get('classification', 'low_priority')
    total_score = scored_entry.get('total_score', 0)
    
    if classification == 'major_insight' or total_score >= CATEGORIES.get('major_insight', 0.8):
        return 'major_insight'
    elif classification == 'daily_summary' or total_score >= CATEGORIES.get('daily_summary', 0.5):
        return 'daily_summary'
    elif classification == 'weekly_report' or total_score >= CATEGORIES.get('weekly_report', 0.3):
        return 'weekly_report'
    else:
        return 'low_priority'


def format_date(date_str: str) -> str:
    """ISO日付文字列を読みやすい形式に変換"""
    try:
        dt = datetime.fromisoformat(date_str.replace('Z', '+00:00'))
        return dt.strftime('%Y-%m-%d %H:%M UTC')
    except:
        return date_str


def format_source(source: str) -> str:
    """ソース名を日本語表示に変換"""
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


def generate_daily_report(scored_entries: List[Dict], original_entries: List[Dict], summary: Dict) -> str:
    """日次レポートMarkdownを生成"""
    today = datetime.now(timezone.utc).strftime('%Y-%m-%d')
    now = datetime.now(timezone.utc).strftime('%Y-%m-%d %H:%M UTC')
    
    # スコア付きエントリをハッシュでマッピング
    scored_map = {e['hash']: e for e in scored_entries}
    
    # 元エントリをハッシュでマッピング
    orig_map = {e.get('hash', ''): e for e in original_entries}
    
    # 分類ごとにグループ化
    categories = defaultdict(list)
    for scored in scored_entries:
        orig = orig_map.get(scored['hash'], {})
        cat = categorize_entry(orig, scored)
        categories[cat].append((scored, orig))
    
    # レポート構築
    lines = []
    lines.append(f"# AIリサーチャー日次レポート: {today}")
    lines.append("")
    lines.append(f"> 生成時刻: {now}")
    lines.append(f"> 収集総数: {summary.get('total_entries', len(scored_entries))}件")
    lines.append("")
    
    # サマリー統計
    cat_counts = summary.get('categories', {})
    lines.append("## 📊 分類サマリー")
    lines.append("")
    lines.append(f"- **重大インサイト (major_insight)**: {cat_counts.get('major_insight', 0)}件")
    lines.append(f"- **日次サマリー (daily_summary)**: {cat_counts.get('daily_summary', 0)}件")
    lines.append(f"- **週次レポート (weekly_report)**: {cat_counts.get('weekly_report', 0)}件")
    lines.append(f"- **低優先度 (low_priority)**: {cat_counts.get('low_priority', 0)}件")
    lines.append("")
    
    # 重大インサイト（最優先）
    if categories.get('major_insight'):
        lines.append("## 🚨 重大インサイト (Major Insights)")
        lines.append("")
        lines.append("> **即座の対応・共有が必要な高インパクト情報**")
        lines.append("")
        for scored, orig in categories['major_insight']:
            lines.append(f"### {orig.get('title', 'No Title')}")
            lines.append(f"- **ソース**: {format_source(orig.get('source', ''))}")
            lines.append(f"- **公開日**: {format_date(orig.get('published', ''))}")
            lines.append(f"- **URL**: {orig.get('url', '')}")
            lines.append(f"- **スコア**: {scored.get('total_score', 0):.3f} (協調:{scored.get('axis_scores',{}).get('ai_human_collab',0):.2f}, マーケ:{scored.get('axis_scores',{}).get('marketing_applicable',0):.2f}, ロードマップ:{scored.get('axis_scores',{}).get('roadmap_contribution',0):.2f}, 時宜:{scored.get('axis_scores',{}).get('timeliness',0):.2f})")
            if orig.get('summary'):
                lines.append(f"- **要約**: {orig['summary'][:300]}...")
            lines.append("")
    
    # 日次サマリー
    if categories.get('daily_summary'):
        lines.append("## 📋 日次サマリー (Daily Summary)")
        lines.append("")
        lines.append("> **今日の重要トピック — チーム共有推奨**")
        lines.append("")
        for scored, orig in categories['daily_summary']:
            lines.append(f"### {orig.get('title', 'No Title')}")
            lines.append(f"- **ソース**: {format_source(orig.get('source', ''))} | **公開**: {format_date(orig.get('published', ''))}")
            lines.append(f"- **URL**: {orig.get('url', '')}")
            lines.append(f"- **スコア**: {scored.get('total_score', 0):.3f}")
            if orig.get('summary'):
                lines.append(f"- **要約**: {orig['summary'][:300]}...")
            lines.append("")
    
    # 週次レポート（主要カテゴリ）
    if categories.get('weekly_report'):
        lines.append("## 📈 週次レポート候補 (Weekly Report Candidates)")
        lines.append("")
        lines.append("> **今週の振り返り・週次レポート掲載候補**")
        lines.append("")
        
        # ソース別にグループ化
        by_source = defaultdict(list)
        for scored, orig in categories['weekly_report']:
            by_source[orig.get('source', 'unknown')].append((scored, orig))
        
        for source, items in sorted(by_source.items()):
            lines.append(f"### {format_source(source)} ({len(items)}件)")
            lines.append("")
            for scored, orig in items:
                score = scored.get('total_score', 0)
                lines.append(f"- **[{score:.2f}]** [{orig.get('title', 'No Title')}]({orig.get('url', '')}) — {format_date(orig.get('published', ''))}")
                if orig.get('summary'):
                    lines.append(f"  > {orig['summary'][:200]}...")
            lines.append("")
    
    # 低優先度（件数のみ）
    low_count = len(categories.get('low_priority', []))
    if low_count > 0:
        lines.append("## 📦 低優先度 (Low Priority)")
        lines.append("")
        lines.append(f"{low_count}件 — 詳細は `researcher_scored.jsonl` 参照")
        lines.append("")
    
    # フッター
    lines.append("---")
    lines.append(f"*Generated by AI Researcher at {now}*")
    lines.append(f"*Config: {CONFIG_PATH.name} | Scoring: {THRESHOLDS}*")
    
    return "\n".join(lines)


def main():
    logger.info("=== AIリサーチャー日次レポート生成開始 ===")
    
    try:
        # データ読み込み
        scored_entries = load_scored_entries()
        original_entries = load_original_entries()
        summary = load_summary()
        
        logger.info(f"読み込み: スコア済み {len(scored_entries)}件, 元データ {len(original_entries)}件")
        
        if not scored_entries:
            logger.warning("スコアリング済みデータがありません。先に researcher_score.py を実行してください。")
            sys.exit(1)
        
        # レポート生成
        report_md = generate_daily_report(scored_entries, original_entries, summary)
        
        # 保存先ディレクトリ作成
        OBSIDIAN_DAILY_DIR.mkdir(parents=True, exist_ok=True)
        
        # ファイル名: YYYY-MM-DD_daily_report.md
        today = datetime.now(timezone.utc).strftime('%Y-%m-%d')
        output_path = OBSIDIAN_DAILY_DIR / f"{today}_daily_report.md"
        
        with open(output_path, 'w', encoding='utf-8') as f:
            f.write(report_md)
        
        logger.info(f"レポート生成完了: {output_path}")
        logger.info("=== 日次レポート生成正常終了 ===")
        
    except Exception as e:
        logger.exception(f"レポート生成エラー: {e}")
        sys.exit(1)


if __name__ == "__main__":
    main()