#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
AIリサーチャー精査スクリプト
収集済みエントリを4軸でスコアリングし、分類・重大インサイトを検出
"""

import json
import yaml
import logging
import sys
from pathlib import Path
from datetime import datetime, timezone
from typing import Dict, List, Any, Tuple

# パス設定
RESEARCHER_DIR = Path(__file__).parent
CONFIG_PATH = RESEARCHER_DIR / "config.yaml"
ENTRIES_PATH = RESEARCHER_DIR / "researcher_entries.jsonl"
LOG_DIR = RESEARCHER_DIR.parent / "logs"

# ログ設定
LOG_DIR.mkdir(exist_ok=True)
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s [%(levelname)s] %(message)s',
    handlers=[
        logging.FileHandler(LOG_DIR / "score.log", encoding='utf-8'),
        logging.StreamHandler(sys.stdout)
    ]
)
logger = logging.getLogger(__name__)

def load_config() -> dict:
    with open(CONFIG_PATH, 'r', encoding='utf-8') as f:
        return yaml.safe_load(f)

CONFIG = load_config()
SCORING = CONFIG.get('scoring', {})
WEIGHTS = SCORING.get('weights', {})
THRESHOLDS = SCORING.get('thresholds', {})
KEYWORDS = SCORING.get('keywords', {})

def score_text(text: str, keyword_lists: Dict[str, List[str]]) -> Dict[str, int]:
    """テキスト内のキーワード出現回数をカウント（大文字小文字区別なし）"""
    text_lower = text.lower()
    scores = {}
    for category, keywords in keyword_lists.items():
        count = sum(1 for kw in keywords if kw.lower() in text_lower)
        scores[category] = count
    return scores

def calculate_score(entry: dict) -> Tuple[float, Dict[str, float]]:
    """エントリの総合スコアと各軸スコアを計算"""
    # タイトルと要約を結合
    text = f"{entry.get('title', '')} {entry.get('summary', '')}"
    
    # 各軸のキーワードマッチ数
    keyword_scores = score_text(text, KEYWORDS)
    
    # 重み付けスコア計算
    weighted_scores = {}
    for axis, weight in WEIGHTS.items():
        count = keyword_scores.get(axis, 0)
        # 対数スケールで飽和させる（最初の1回が最も重要）
        if count > 0:
            weighted_scores[axis] = weight * (1 + 0.5 * (count - 1))
        else:
            weighted_scores[axis] = 0.0
    
    total_score = sum(weighted_scores.values())
    return total_score, weighted_scores

def classify_entry(score: float) -> str:
    """スコアから分類を決定"""
    if score >= THRESHOLDS.get('major_insight', 1.5):
        return "major_insight"
    elif score >= THRESHOLDS.get('daily_summary', 0.8):
        return "daily_summary"
    elif score >= THRESHOLDS.get('weekly_report', 0.3):
        return "weekly_report"
    else:
        return "low_priority"

def load_entries() -> List[dict]:
    """JSONLからエントリを読み込み"""
    entries = []
    if ENTRIES_PATH.exists():
        with open(ENTRIES_PATH, 'r', encoding='utf-8') as f:
            for line in f:
                line = line.strip()
                if line:
                    try:
                        entries.append(json.loads(line))
                    except json.JSONDecodeError:
                        pass
    return entries

def main():
    logger.info("=== AIリサーチャー精査開始 ===")
    
    entries = load_entries()
    logger.info(f"読み込みエントリ数: {len(entries)}")
    
    if not entries:
        logger.warning("エントリがありません")
        return
    
    # スコアリング実行
    results = []
    categories = {"major_insight": 0, "daily_summary": 0, "weekly_report": 0, "low_priority": 0}
    major_insights = []
    
    for entry in entries:
        total_score, axis_scores = calculate_score(entry)
        classification = classify_entry(total_score)
        
        result = {
            'hash': entry.get('hash', ''),
            'title': entry.get('title', ''),
            'source': entry.get('source', ''),
            'published': entry.get('published', ''),
            'total_score': round(total_score, 3),
            'axis_scores': {k: round(v, 3) for k, v in axis_scores.items()},
            'classification': classification
        }
        results.append(result)
        categories[classification] += 1
        
        if classification == "major_insight":
            major_insights.append(result)
    
    # 結果出力
    logger.info("=== 分類結果 ===")
    for cat, count in categories.items():
        logger.info(f"  {cat}: {count}件")
    
    logger.info(f"=== 重大インサイト: {len(major_insights)}件 ===")
    for insight in major_insights:
        logger.info(f"  [{insight['total_score']}] {insight['title'][:80]}... (source: {insight['source']})")
        logger.info(f"    軸スコア: {insight['axis_scores']}")
    
    # 詳細JSON保存
    output_path = RESEARCHER_DIR / "researcher_scored.jsonl"
    with open(output_path, 'w', encoding='utf-8') as f:
        for r in results:
            f.write(json.dumps(r, ensure_ascii=False) + '\n')
    logger.info(f"スコア結果保存: {output_path}")
    
    # サマリー保存
    summary = {
        'scored_at': datetime.now(timezone.utc).isoformat(),
        'total_entries': len(entries),
        'categories': categories,
        'major_insights_count': len(major_insights),
        'major_insights': major_insights
    }
    summary_path = RESEARCHER_DIR / "score_summary.json"
    with open(summary_path, 'w', encoding='utf-8') as f:
        json.dump(summary, f, ensure_ascii=False, indent=2)
    logger.info(f"サマリー保存: {summary_path}")
    
    logger.info("=== 精査正常終了 ===")

if __name__ == "__main__":
    main()