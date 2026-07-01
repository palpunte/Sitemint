#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
AIリサーチャー収集スクリプト
外部情報源からAI/テック情報を収集し、rawデータとして保存
"""

import os
import sys
import json
import hashlib
import asyncio
import aiohttp
import feedparser
import yaml
import logging
from datetime import datetime, timezone
from pathlib import Path
from typing import Dict, List, Any, Optional
from urllib.parse import urljoin, urlparse

# ログ設定
LOG_DIR = Path(__file__).parent.parent / "logs"
LOG_DIR.mkdir(exist_ok=True)

logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s [%(levelname)s] %(message)s',
    handlers=[
        logging.FileHandler(LOG_DIR / "collect.log", encoding='utf-8'),
        logging.StreamHandler(sys.stdout)
    ]
)
logger = logging.getLogger(__name__)

CONFIG_PATH = Path(__file__).parent / "config.yaml"
ENTRIES_PATH = Path(__file__).parent / "researcher_entries.jsonl"
RAW_DIR = Path(__file__).parent.parent / "obsidian-vault" / "01_raw_sources"

# --- 設定読み込み ---
def load_config() -> dict:
    with open(CONFIG_PATH, 'r', encoding='utf-8') as f:
        return yaml.safe_load(f)

CONFIG = load_config()

# --- 重複チェック用ハッシュ生成 ---
def gen_hash(url: str, title: str) -> str:
    return hashlib.sha256(f"{url}{title}".encode()).hexdigest()[:16]

# --- 既存エントリの読み込み ---
def load_existing_hashes() -> set:
    hashes = set()
    if ENTRIES_PATH.exists():
        with open(ENTRIES_PATH, 'r', encoding='utf-8') as f:
            for line in f:
                try:
                    entry = json.loads(line.strip())
                    hashes.add(entry.get('hash', ''))
                except:
                    pass
    return hashes

# --- エントリ保存 ---
def save_entry(entry: dict):
    with open(ENTRIES_PATH, 'a', encoding='utf-8') as f:
        f.write(json.dumps(entry, ensure_ascii=False) + '\n')

# --- RSS/Atom パース共通 ---
def parse_rss_atom(url: str, source_name: str) -> List[Dict]:
    """RSS/Atomフィードをパースしてエントリリストを返す"""
    entries = []
    try:
        feed = feedparser.parse(url)
        for entry in feed.entries[:50]:  # 最大50件
            # タイトル取得
            title = entry.get('title', '').strip()
            # URL取得 (Atomのlink href優先、RSSのlink次点)
            link = ''
            if 'links' in entry:
                for l in entry.links:
                    if l.get('rel') == 'alternate' or l.get('type') == 'text/html':
                        link = l.get('href', '')
                        break
                if not link and entry.links:
                    link = entry.links[0].get('href', '')
            if not link:
                link = entry.get('link', '')
            
            # 日付取得
            published = ''
            for key in ('published_parsed', 'updated_parsed', 'created_parsed'):
                if key in entry and entry[key]:
                    try:
                        published = datetime(*entry[key][:6], tzinfo=timezone.utc).isoformat()
                        break
                    except:
                        pass
            if not published:
                published = datetime.now(timezone.utc).isoformat()
            
            # 要約
            summary = entry.get('summary', '') or entry.get('description', '') or ''
            
            entries.append({
                'title': title,
                'url': link,
                'published': published,
                'summary': summary[:500],
                'source': source_name
            })
        logger.info(f"[{source_name}] RSS/Atomパース完了: {len(entries)}件")
    except Exception as e:
        logger.error(f"[{source_name}] RSS/Atomパースエラー: {e}")
    return entries

# --- arXiv API ---
async def fetch_arxiv(session: aiohttp.ClientSession, source_config: dict) -> List[Dict]:
    entries = []
    params = {
        'search_query': ' OR '.join([f'cat:{c}' for c in source_config.get('params', {}).get('categories', ['cs.AI'])]),
        'start': 0,
        'max_results': source_config.get('params', {}).get('max_results', 50),
        'sortBy': 'submittedDate',
        'sortOrder': 'descending'
    }
    try:
        async with session.get('http://export.arxiv.org/api/query', params=params) as resp:
            xml = await resp.text()
            # 簡易パース
            import re
            for entry_xml in re.findall(r'<entry>.*?</entry>', xml, re.DOTALL):
                title_match = re.search(r'<title>(.*?)</title>', entry_xml, re.DOTALL)
                link_match = re.search(r'<link[^>]*title="abstract"[^>]*href="([^"]*)"', entry_xml)
                if not link_match:
                    link_match = re.search(r'<id>(.*?)</id>', entry_xml)
                summary_match = re.search(r'<summary>(.*?)</summary>', entry_xml, re.DOTALL)
                published_match = re.search(r'<published>(.*?)</published>', entry_xml)
                
                if title_match and link_match:
                    title = re.sub(r'\s+', ' ', title_match.group(1)).strip()
                    link = link_match.group(1).strip()
                    summary = re.sub(r'\s+', ' ', summary_match.group(1) if summary_match else '').strip()[:500]
                    published = published_match.group(1).strip() if published_match else datetime.now(timezone.utc).isoformat()
                    
                    entries.append({
                        'title': title,
                        'url': link,
                        'published': published,
                        'summary': summary,
                        'source': source_config['name']
                    })
        logger.info(f"[arxiv] 収集完了: {len(entries)}件")
    except Exception as e:
        logger.error(f"[arxiv] 収集エラー: {e}")
    return entries

# --- HackerNews API ---
async def fetch_hackernews(session: aiohttp.ClientSession, source_config: dict) -> List[Dict]:
    entries = []
    params = source_config.get('params', {})
    try:
        # Top stories
        async with session.get('https://hacker-news.firebaseio.com/v0/topstories.json') as resp:
            story_ids = await resp.json()
        
        ai_keywords = [k.lower() for k in params.get('ai_keywords', [])]
        max_collect = params.get('max_collect', 10)
        collected = 0
        
        for story_id in story_ids[:50]:  # 最大50件チェック
            if collected >= max_collect:
                break
            try:
                async with session.get(f'https://hacker-news.firebaseio.com/v0/item/{story_id}.json') as resp:
                    story = await resp.json()
                if not story or story.get('type') != 'story':
                    continue
                title = story.get('title', '').lower()
                if not any(kw in title for kw in ai_keywords):
                    continue
                entries.append({
                    'title': story.get('title', ''),
                    'url': story.get('url', f"https://news.ycombinator.com/item?id={story_id}"),
                    'published': datetime.fromtimestamp(story.get('time', 0), tz=timezone.utc).isoformat(),
                    'summary': story.get('text', '')[:500] if story.get('text') else '',
                    'source': source_config['name']
                })
                collected += 1
            except:
                continue
        logger.info(f"[hackernews] 収集完了: {len(entries)}件")
    except Exception as e:
        logger.error(f"[hackernews] 収集エラー: {e}")
    return entries

# --- RSS Feed収集 ---
async def fetch_rss_feed(session: aiohttp.ClientSession, source_config: dict) -> List[Dict]:
    entries = []
    params = source_config.get('params', {})
    url = params.get('url', '')
    max_items = params.get('max_items', 10)
    try:
        async with session.get(url) as resp:
            xml = await resp.text()
        feed = feedparser.parse(xml)
        for entry in feed.entries[:max_items]:
            title = entry.get('title', '').strip()
            link = entry.get('link', '')
            # Atomのlink href対応
            if 'links' in entry:
                for l in entry.links:
                    if l.get('rel') == 'alternate' or l.get('type') == 'text/html':
                        link = l.get('href', link)
                        break
            
            published = ''
            for key in ('published_parsed', 'updated_parsed'):
                if key in entry and entry[key]:
                    try:
                        published = datetime(*entry[key][:6], tzinfo=timezone.utc).isoformat()
                        break
                    except:
                        pass
            if not published:
                published = datetime.now(timezone.utc).isoformat()
            
            summary = entry.get('summary', '') or entry.get('description', '') or ''
            
            entries.append({
                'title': title,
                'url': link,
                'published': published,
                'summary': summary[:500],
                'source': source_config['name']
            })
        logger.info(f"[{source_config['name']}] RSS収集完了: {len(entries)}件")
    except Exception as e:
        logger.error(f"[{source_config['name']}] RSS収集エラー: {e}")
    return entries

# --- メイン収集関数 ---
async def collect_all() -> List[Dict]:
    all_entries = []
    existing_hashes = load_existing_hashes()
    
    async with aiohttp.ClientSession() as session:
        tasks = []
        for source in CONFIG.get('sources', []):
            if not source.get('enabled', True):
                continue
            plugin = source.get('plugin', '')
            if plugin == 'arxiv':
                tasks.append(fetch_arxiv(session, source))
            elif plugin == 'hackernews':
                tasks.append(fetch_hackernews(session, source))
            elif plugin in ('rss_feed', 'blog_rss'):
                tasks.append(fetch_rss_feed(session, source))
        
        results = await asyncio.gather(*tasks, return_exceptions=True)
        
        for i, result in enumerate(results):
            if isinstance(result, Exception):
                logger.error(f"収集タスクエラー: {result}")
                continue
            source_name = CONFIG.get('sources', [{}])[i].get('name', f'source_{i}')
            for entry in result:
                h = gen_hash(entry['url'], entry['title'])
                if h in existing_hashes:
                    continue
                entry['hash'] = h
                entry['collected_at'] = datetime.now(timezone.utc).isoformat()
                all_entries.append(entry)
                existing_hashes.add(h)
    
    # 保存
    RAW_DIR.mkdir(parents=True, exist_ok=True)
    for entry in all_entries:
        save_entry(entry)
        # Rawファイル保存
        source_dir = RAW_DIR / entry['source']
        source_dir.mkdir(parents=True, exist_ok=True)
        fname = f"{entry['hash']}.json"
        with open(source_dir / fname, 'w', encoding='utf-8') as f:
            json.dump(entry, f, ensure_ascii=False, indent=2)
    
    logger.info(f"収集完了: 新規 {len(all_entries)}件 (重複除外済み)")
    return all_entries

# --- メイン ---
async def main():
    logger.info("=== AIリサーチャー収集開始 ===")
    try:
        entries = await collect_all()
        # 成功ログ
        with open(LOG_DIR / "success.log", 'a', encoding='utf-8') as f:
            f.write(f"{datetime.now(timezone.utc).isoformat()} 収集成功: {len(entries)}件\n")
        logger.info("=== 収集正常終了 ===")
    except Exception as e:
        logger.exception(f"収集エラー: {e}")
        with open(LOG_DIR / "error.log", 'a', encoding='utf-8') as f:
            f.write(f"{datetime.now(timezone.utc).isoformat()} 収集エラー: {e}\n")
        sys.exit(1)

if __name__ == "__main__":
    asyncio.run(main())