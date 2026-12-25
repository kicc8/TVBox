# coding=utf-8
# 小蜜蜂影院 xmfyy.com TVBox 爬虫 (合并优化版)
# 融合两版优点:
#  - 网络层: 优先 self.fetch, 回退 urllib + gzip + ssl + gbk (来自 07-28 版)
#  - 图片:   真实 localProxy 魔法字节识别 + proxy:// 包裹 (来自 07-28 版)
#  - 翻页:   正确 /page/P + 自适应 pagecount (来自 07-27 版)
#  - 分类:   首页动态解析 + 静态兜底 (来自 07-27 版)
#  - 详情:   健壮元数据 + 《》标题 + sid/nid 排序 (来自 07-27 版)
#  - 卡片:   容错多步解析 (来自 07-28 版)
import re
import json
import base64
import gzip
import ssl
from urllib.parse import quote, unquote
import urllib.request

try:
    from base.spider import Spider as _Base
except Exception:
    class _Base(object):
        def init(self, extend=""):
            pass

        def getName(self):
            return "xmfyy"

        def isVideoFormat(self, url):
            return False

        def manualVideoCheck(self):
            pass

        def destroy(self):
            pass


# 发布页 https://xmfyy.xyz
# HOST = "https://xmfyy.com"
# HOST = "https://xmfyy.vip"

HOST = "https://xmfyy.cc"

# 透明 1x1 GIF (空图兜底)
_GIF = base64.b64decode("R0lGODlhAQABAIAAAAAAAP///yH5BAEAAAAALAAAAAABAAEAAAIBRAA7")

# ===================== 模块级预编译正则 =====================
_RE_CLASS = re.compile(r'/index\.php/vod/type/id/(\d+)\.html"[^>]*>([^<]+?)</a>')
_RE_PLAY = re.compile(
    r'href="(/index\.php/vod/play/id/(\d+)/sid/(\d+)/nid/(\d+)\.html)"[^>]*>([^<]*)<')
_RE_TAB = re.compile(r'hl-tabs-btn[^>]*alt="([^"]+)"')
# 注意: 简单正则 \{.*?\} 在多对象/嵌套页面会错位, 必须用括号深度匹配
_RE_PLAYER = re.compile(r'var player_aaaa\s*=\s*')
_RE_PFROM = re.compile(r'"from"\s*:\s*"([^"]*)"')
_RE_PENC = re.compile(r'"encrypt"\s*:\s*(\d+)')
_RE_META = re.compile(r'<em class="hl-text-muted">([^<：:]+)[：:]</em>(.*?)</li>', re.S)
_RE_POSTER = re.compile(r'data-original="([^"]+)"')
_RE_DESC = re.compile(r'class="hl-content[^"]*"[^>]*>(.*?)</div>', re.S)
_RE_REMARK = re.compile(r'class="hl-lc-1 remarks">([^<]*)<')

CLASS_FALLBACK = [
    {"type_id": "1", "type_name": "电影"}, {"type_id": "2", "type_name": "连续剧"},
    {"type_id": "3", "type_name": "综艺"}, {"type_id": "4", "type_name": "动漫"},
    {"type_id": "13", "type_name": "国产剧"}, {"type_id": "14", "type_name": "港台剧"},
    {"type_id": "15", "type_name": "日韩剧"}, {"type_id": "16", "type_name": "欧美剧"},
    {"type_id": "38", "type_name": "纪录片"}, {"type_id": "6", "type_name": "动作片"},
    {"type_id": "7", "type_name": "喜剧片"}, {"type_id": "8", "type_name": "爱情片"},
    {"type_id": "9", "type_name": "科幻片"}, {"type_id": "10", "type_name": "恐怖片"},
    {"type_id": "11", "type_name": "剧情片"}, {"type_id": "12", "type_name": "战争片"},
    {"type_id": "21", "type_name": "悬疑片"}, {"type_id": "28", "type_name": "动漫"},
    {"type_id": "39", "type_name": "番剧"},
]

VIP_HOSTS = ("v.qq.com", "v.youku.com", "iqiyi.com", "bilibili.com",
             "mgtv.com", "letv.com", "pptv.com", "sohu.com", "1905.com")
VIP_FROM = ("qq", "youku", "iqiyi", "bili", "bilibili", "mgtv", "letv",
            "pptv", "sohu", "tx", "tengxun")

UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36")


class Spider(_Base):

    def init(self, extend=""):
        self.host = HOST
        if extend and extend.startswith("http"):
            self.host = extend.rstrip("/")
        self.timeout = 15
        self.headers = {
            "User-Agent": UA,
            "Accept-Language": "zh-CN,zh;q=0.9",
            "Referer": self.host + "/",
        }

    def getName(self):
        return "小蜜蜂影院"

    def isVideoFormat(self, url):
        return False

    def manualVideoCheck(self):
        return False

    # ---------- 网络 ----------
    def _fetch(self, url):
        if url.startswith("/"):
            url = self.host + url
        # 优先使用 dr_py 原生 fetch, 失败回退 urllib
        try:
            if hasattr(self, "fetch") and callable(self.fetch):
                resp = self.fetch(url, headers=self.headers)
                if isinstance(resp, bytes):
                    return resp.decode("utf-8", "ignore")
                if isinstance(resp, str):
                    return resp
                if hasattr(resp, "text"):
                    return resp.text
                if hasattr(resp, "_data"):
                    d = resp._data
                    return d.decode("utf-8", "ignore") if hasattr(d, "decode") else str(d)
                return str(resp)
        except Exception:
            pass
        req = urllib.request.Request(url, headers=self.headers)
        ctx = ssl._create_unverified_context()
        r = urllib.request.urlopen(req, timeout=self.timeout, context=ctx)
        data = r.read()
        if data[:2] == b"\x1f\x8b":
            data = gzip.decompress(data)
        try:
            return data.decode("utf-8", "ignore")
        except Exception:
            return data.decode("gbk", "ignore")

    # ---------- 图片代理 ----------
    def _proxy_img(self, pic):
        if not pic:
            return "proxy://do=py&t=gif"
        if pic.startswith("//"):
            pic = "https:" + pic
        elif pic.startswith("/"):
            pic = self.host + pic
        return "proxy://do=py&url=" + quote(pic, safe="")

    def _gif(self):
        return [200, {
            "Content-Type": "image/gif",
            "Content-Length": str(len(_GIF)),
            "Accept-Ranges": "bytes",
        }, _GIF]

    @staticmethod
    def _extract_player(html):
        """括号深度匹配提取 var player_aaaa = {...}; 返回 dict 或 None"""
        m = _RE_PLAYER.search(html)
        if not m:
            return None
        try:
            i = html.index("{", m.end())
        except ValueError:
            return None
        depth = 0
        for j in range(i, len(html)):
            if html[j] == "{":
                depth += 1
            elif html[j] == "}":
                depth -= 1
                if depth == 0:
                    try:
                        return json.loads(html[i:j + 1])
                    except Exception:
                        return None
        return None

    def localProxy(self, param):
        url = ""
        if isinstance(param, dict):
            if param.get("t") == "gif" or not param.get("url"):
                return self._gif()
            url = param.get("url", "")
        else:
            s = str(param)
            if "t=gif" in s or "url=" not in s:
                return self._gif()
            m = re.search(r"url=([^&]+)", s)
            url = unquote(m.group(1)) if m else ""
        if not url:
            return self._gif()
        try:
            req = urllib.request.Request(
                url, headers={"User-Agent": UA, "Referer": self.host + "/"})
            ctx = ssl._create_unverified_context()
            r = urllib.request.urlopen(req, timeout=self.timeout, context=ctx)
            data = r.read()
            if data[:2] == b"\xff\xd8":
                ct = "image/jpeg"
            elif data[:8] == b"\x89PNG\r\n\x1a\n":
                ct = "image/png"
            elif data[:6] in (b"GIF87a", b"GIF89a"):
                ct = "image/gif"
            elif data[:4] == b"RIFF" and data[8:12] == b"WEBP":
                ct = "image/webp"
            else:
                return self._gif()
            return [200, {
                "Content-Type": ct,
                "Content-Length": str(len(data)),
                "Accept-Ranges": "bytes",
            }, data]
        except Exception:
            return self._gif()

    # ---------- 列表解析 (容错多步) ----------
    def _parse_cards(self, html):
        items = []
        seen = set()
        for block in re.findall(r'<li class="hl-list-item.*?</li>', html, re.S):
            mid = re.search(r'/index\.php/vod/detail/id/(\d+)\.html', block)
            if not mid:
                continue
            vid = mid.group(1)
            if vid in seen:
                continue
            mname = re.search(r'title="([^"]+)"', block)
            name = mname.group(1).strip() if mname else ""
            mpic = re.search(r'data-original="([^"]+)"', block)
            pic = self._proxy_img(mpic.group(1).strip() if mpic else "")
            mrem = _RE_REMARK.search(block)
            remarks = mrem.group(1).strip() if mrem else ""
            seen.add(vid)
            items.append({
                "vod_id": vid,
                "vod_name": name,
                "vod_pic": pic,
                "vod_remarks": remarks,
            })
        return items

    # ---------- 接口 ----------
    def homeContent(self, filter):
        classes = []
        try:
            html = self._fetch("/")
            found = _RE_CLASS.findall(html)
            seen = set()
            for tid, nm in found:
                if tid in seen:
                    continue
                seen.add(tid)
                classes.append({"type_id": tid, "type_name": nm.strip()})
        except Exception:
            classes = []
        if not classes:
            classes = [dict(c) for c in CLASS_FALLBACK]
        return {"class": classes, "filters": {}}

    def homeVideoContent(self):
        try:
            items = self._parse_cards(self._fetch("/"))
            if len(items) < 6:
                items = self._parse_cards(self._fetch("/index.php/vod/type/id/1.html"))
            return {"list": items}
        except Exception as e:
            return {"list": [{"vod_name": "[首页错误] " + str(e)}]}

    def categoryContent(self, tid, pg, filter, extend):
        pg = int(pg) if str(pg).isdigit() else 1
        try:
            url = "%s/index.php/vod/type/id/%s/page/%s.html" % (self.host, tid, pg)
            items = self._parse_cards(self._fetch(url))
        except Exception as e:
            return {"list": [{"vod_name": "[分类错误] " + str(e)}],
                    "page": pg, "pagecount": 1, "limit": 24, "total": 0}
        # 自适应 pagecount: 有数据才允许翻下一页
        pagecount = pg + 1 if items else pg
        return {"list": items, "page": pg, "pagecount": pagecount,
                "limit": len(items), "total": pagecount * 48}

    def searchContent(self, key, quick, pg="1"):
        pg = int(pg) if str(pg).isdigit() else 1
        try:
            url = "%s/index.php/vod/search.html?wd=%s&page=%s" % (self.host, quote(key), pg)
            items = self._parse_cards(self._fetch(url))
            seen = set()
            uniq = []
            for it in items:
                if it["vod_id"] in seen:
                    continue
                seen.add(it["vod_id"])
                uniq.append(it)
        except Exception as e:
            return {"list": [{"vod_name": "[搜索错误] " + str(e)}],
                    "page": pg, "pagecount": 1, "limit": 24, "total": 0}
        pagecount = pg + 1 if uniq else pg
        return {"list": uniq, "page": pg, "pagecount": pagecount,
                "limit": len(uniq), "total": pagecount * 48}

    def detailContent(self, ids):
        try:
            vid = ids[0]
            html = self._fetch("/index.php/vod/detail/id/%s.html" % vid)

            # 标题: 优先《片名》
            title = ""
            mb = re.search(r"《([^》]+)》", html)
            if mb:
                title = mb.group(1).strip()
            else:
                mt = re.search(r"<title>(.*?)</title>", html)
                if mt:
                    t = mt.group(1).split("_")[0].split("-")[0].split("|")[0].strip()
                    title = t.replace("《", "").replace("》", "")

            # 海报
            mpic = _RE_POSTER.search(html)
            pic = self._proxy_img(mpic.group(1).strip() if mpic else "")

            # 元数据
            meta = {}
            for m in _RE_META.finditer(html):
                label = m.group(1).strip()
                body = m.group(2)
                texts = re.findall(r'>([^<]+)<', body)
                texts = [t.strip() for t in texts if t.strip() and t.strip() != "/"]
                val = "/".join(texts) if texts else re.sub(r'<[^>]+>', '', body).strip()
                if val:
                    meta[label] = val

            # 简介
            mdesc = _RE_DESC.search(html)
            desc = re.sub(r'<[^>]+>', '', mdesc.group(1)).strip() if mdesc else ""

            # 剧集: 按 sid/nid 归并排序
            tabs = _RE_TAB.findall(html)
            episodes = {}
            for m in _RE_PLAY.finditer(html):
                _u, _id, sid, nid, epname = m.groups()
                sid = int(sid)
                nid = int(nid)
                epname = epname.strip()
                episodes.setdefault(sid, {})
                if nid not in episodes[sid] or (epname and not episodes[sid][nid]):
                    episodes[sid][nid] = epname

            play_from = []
            play_url = []
            for sid in sorted(episodes.keys()):
                name_tab = tabs[sid - 1] if 0 <= sid - 1 < len(tabs) else "线路%d" % sid
                play_from.append(name_tab)
                parts = []
                for nid in sorted(episodes[sid].keys()):
                    ep = episodes[sid][nid] or "第%02d集" % nid
                    pp = "%s/index.php/vod/play/id/%s/sid/%s/nid/%s.html" % (self.host, vid, sid, nid)
                    parts.append("%s$%s" % (ep, pp))
                play_url.append("#".join(parts))

            if not play_from:
                play_from = ["线路"]
                play_url = ["正片$%s/index.php/vod/play/id/%s/sid/1/nid/1.html" % (self.host, vid)]

            vod = {
                "vod_id": vid,
                "vod_name": title,
                "vod_pic": pic,
                "vod_remarks": meta.get("状态", ""),
                "vod_year": meta.get("年份", ""),
                "vod_area": meta.get("地区", ""),
                "vod_actor": meta.get("主演", ""),
                "vod_director": meta.get("导演", ""),
                "vod_content": desc,
                "type_name": meta.get("类型", ""),
                "vod_play_from": "$$$".join(play_from),
                "vod_play_url": "$$$".join(play_url),
            }
            return {"list": [vod]}
        except Exception as e:
            return {"list": [{"vod_name": "[详情错误] " + str(e)}]}

    def playerContent(self, flag, id, vipFlags):
        try:
            if not id.startswith("http"):
                id = (self.host + id) if id.startswith("/") else (self.host + "/" + id)
            html = self._fetch(id)
            url = ""
            frm = ""
            enc = 0
            # 只认 player_aaaa 对象内的 url (避免抽到页面其它配置 "url")
            j = self._extract_player(html)
            if j:
                url = (j.get("url") or "").replace("\\/", "/")
                frm = j.get("from", "")
                enc = int(j.get("encrypt", 0) or 0)
            hdr = {"User-Agent": UA, "Referer": self.host + "/"}
            if not url:
                # 取不到直链 -> 交 TVBox 解析本站播放页
                return {"parse": 1, "url": id, "header": hdr}
            is_vip = any(h in url for h in VIP_HOSTS) or str(frm).lower() in VIP_FROM
            if is_vip:
                # VIP 平台页: 优先用真实平台地址, 否则回退本站播放页
                if any(h in url for h in VIP_HOSTS):
                    return {"parse": 1, "url": url, "header": hdr}
                return {"parse": 1, "url": id, "header": hdr}
            if ("m3u8" in url or "mp4" in url or "ts" in url) and enc == 0:
                return {"parse": 0, "url": url, "header": hdr}
            return {"parse": 1, "url": id, "header": hdr}
        except Exception:
            return {"parse": 1, "url": id, "header": {}}

    def destroy(self):
        pass


if __name__ == "__main__":
    s = Spider()
    s.init()
    print("== home classes ==")
    print(json.dumps(s.homeContent(False)["class"][:6], ensure_ascii=False))
    print("== category 电影 p1 ==")
    c = s.categoryContent("1", 1, "", {})
    print("items:", len(c["list"]), "pagecount:", c["pagecount"])
    print("== search 庆余年 ==")
    sr = s.searchContent("庆余年", False, 1)
    print("items:", len(sr["list"]))
    print("== detail 179572 ==")
    d = s.detailContent(["179572"])
    v = d["list"][0]
    print("name:", v["vod_name"], "| from:", v["vod_play_from"])
    print("== player ==")
    pc = s.playerContent("线路2", "%s/index.php/vod/play/id/179572/sid/2/nid/1.html" % s.host, "")
    print(pc)
