import os
import json
import random
import time
import urllib.parse
from datetime import datetime
import requests
from bs4 import BeautifulSoup
from flask import Flask, render_template_string, request, jsonify

app = Flask(__name__)

# Lưu dữ liệu ngay tại thư mục hiện hành (phù hợp chạy trên Render)
FILE_PATH = os.path.join(os.getcwd(), "vocab.json")
NOTES_PATH = os.path.join(os.getcwd(), "grammar_notes.txt")

if not os.path.exists(FILE_PATH):
    with open(FILE_PATH, "w", encoding="utf-8") as f:
        json.dump([], f, ensure_ascii=False, indent=2)

if not os.path.exists(NOTES_PATH):
    with open(NOTES_PATH, "w", encoding="utf-8") as f:
        f.write("# Ghi chú ngữ pháp chép tay của bạn\n\n- Cấu trúc 1: S + V + O\n- Cấu trúc 2: It takes + sb + time + to V")


def save_vocab(data):
    try:
        with open(FILE_PATH, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=2)
    except Exception as e:
        print(f"❌ Lỗi ghi vocab.json: {e}")


def detect_word_type(word):
    \"\"\"Đoán từ loại dựa trên hậu tố tiếng Anh\"\"\"
    w = word.lower().strip()
    if w.endswith(('tion', 'sion', 'ment', 'ness', 'ity', 'ance', 'ence', 'ship', 'dom')):
        return 'Danh từ (n)'
    elif w.endswith(('able', 'ible', 'ful', 'less', 'ous', 'ive', 'al', 'ic')):
        return 'Tính từ (adj)'
    elif w.endswith(('ly',)):
        return 'Trạng từ (adv)'
    elif w.endswith(('ize', 'ise', 'ate', 'fy')):
        return 'Động từ (v)'
    return 'Từ vựng'


def refine_grammar_meaning(word, text):
    \"\"\"Chuẩn hóa ngữ pháp cho nghĩa tiếng Việt (Ví dụ đuôi -tion -> Sự ...)\"\"\"
    if not text:
        return text
    w_lower = word.lower().strip()
    t_lower = text.lower().strip()

    noun_suffixes = ('tion', 'sion', 'ment', 'ness', 'ity', 'ance', 'ence', 'ship', 'dom')
    if any(w_lower.endswith(suf) for suf in noun_suffixes):
        prefixes = ('sự ', 'quá trình ', 'tính ', 'niềm ', 'việc ', 'khả năng ')
        if not any(t_lower.startswith(p) for p in prefixes):
            return f"Sự {t_lower}"
    return text


def read_vocab():
    \"\"\"Đọc file từ vựng và tự động bổ sung trường còn thiếu\"\"\"
    try:
        with open(FILE_PATH, "r", encoding="utf-8") as f:
            data = json.load(f)
    except Exception:
        data = []

    updated = False
    base_time = int(time.time() * 1000)
    for idx, w in enumerate(data):
        if 'id' not in w:
            w['id'] = base_time + idx
            updated = True
        if 'level' not in w:
            w['level'] = 1
            updated = True
        if 'wrong_count' not in w:
            w['wrong_count'] = 0
            updated = True
        if 'created_at' not in w:
            w['created_at'] = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
            updated = True
        if 'type' not in w:
            w['type'] = detect_word_type(w.get('english', ''))
            updated = True

    if updated:
        save_vocab(data)
    return data


# ====== CHỨC NĂNG DỊCH THÔNG MINH ======
def translate_soha(word):
    word = word.strip()
    if not word:
        return "", ""

    headers = {
        'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36'
    }

    raw_translation = ""

    # 1. Google Translate API
    try:
        gt_url = f"https://translate.googleapis.com/translate_a/single?client=gtx&sl=en&tl=vi&dt=t&q={urllib.parse.quote(word)}"
        res = requests.get(gt_url, headers=headers, timeout=4)
        if res.status_code == 200:
            data = res.json()
            if data and data[0] and data[0][0] and data[0][0][0]:
                raw_translation = data[0][0][0]
    except Exception:
        pass

    # 2. MyMemory API
    if not raw_translation:
        try:
            mm_url = f"https://api.mymemory.translated.net/get?q={urllib.parse.quote(word)}&langpair=en|vi"
            res = requests.get(mm_url, headers=headers, timeout=4)
            if res.status_code == 200:
                text = res.json().get('responseData', {}).get('translatedText', '')
                if text and text.lower() != word.lower():
                    raw_translation = text
        except Exception:
            pass

    # 3. Soha Dict
    if not raw_translation:
        try:
            url = f"http://tratu.soha.vn/dict/en_vn/{urllib.parse.quote(word)}"
            res = requests.get(url, headers=headers, timeout=4)
            if res.status_code == 200:
                soup = BeautifulSoup(res.text, 'html.parser')
                meanings = [
                    tag.get_text(strip=True)
                    for tag in soup.select('div.m-top20 ul li, h5, div.section-5 h5')
                    if tag.get_text(strip=True)
                    and not tag.get_text(strip=True).startswith(("Xem từ", "Từ điển"))
                    and len(tag.get_text(strip=True)) < 80
                ]
                if meanings:
                    raw_translation = ", ".join(meanings[:3])
        except Exception:
            pass

    final_translation = refine_grammar_meaning(word, raw_translation)
    word_type = detect_word_type(word)
    return final_translation, word_type


# ====== API ENDPOINTS (TAB 1, 2, 3, 4) ======
@app.route('/api/translate', methods=['POST'])
def api_translate():
    data = request.json or {}
    vi, wtype = translate_soha(data.get('english', ''))
    return jsonify({'vietnamese': vi, 'type': wtype})


@app.route('/api/words', methods=['GET'])
def get_words():
    words = read_vocab()
    words.sort(key=lambda x: str(x.get('created_at', '')), reverse=True)
    return jsonify(words)


@app.route('/api/words', methods=['POST'])
def add_word():
    data = request.json or {}
    english = data.get('english', '').strip()
    vietnamese = data.get('vietnamese', '').strip()
    if not english or not vietnamese:
        return jsonify({'error': 'Vui lòng nhập đủ Anh và Việt'}), 400

    words = read_vocab()
    if any(w.get('english', '').lower() == english.lower() for w in words):
        return jsonify({'success': True, 'duplicate': True})

    new_item = {
        'id': int(time.time() * 1000) + random.randint(1, 999),
        'english': english,
        'vietnamese': vietnamese,
        'type': data.get('type') or detect_word_type(english),
        'level': 1,
        'wrong_count': 0,
        'created_at': datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    }
    words.append(new_item)
    save_vocab(words)
    return jsonify({'success': True, 'word': new_item})


@app.route('/api/words/<int:word_id>', methods=['DELETE'])
def delete_word(word_id):
    words = [w for w in read_vocab() if w.get('id') != word_id]
    save_vocab(words)
    return jsonify({'success': True})


@app.route('/api/quiz/batch', methods=['GET'])
def get_quiz_batch():
    mode = request.args.get('mode', '1')
    all_words = read_vocab()
    if not all_words:
        return jsonify({'empty': True, 'words': [], 'counts': {}})

    counts = {str(lvl): sum(1 for w in all_words if w.get('level', 1) == lvl) for lvl in range(1, 7)}
    counts['hell'] = sum(1 for w in all_words if w.get('wrong_count', 0) >= 2)

    if mode == 'hell':
        pool = [w for w in all_words if w.get('wrong_count', 0) >= 2]
        pool.sort(key=lambda x: x.get('wrong_count', 0), reverse=True)
    else:
        target_level = int(mode)
        pool = [w for w in all_words if w.get('level', 1) == target_level]
        random.shuffle(pool)

    batch = pool[:10]

    prepared = []
    for w in batch:
        item = dict(w)
        if mode in ['1', '2']:
            others = [x for x in all_words if x.get('id') != w.get('id')]
            random.shuffle(others)
            distractors = others[:3]
            if mode == '1':
                opts = [w['vietnamese']] + [d['vietnamese'] for d in distractors]
            else:
                opts = [w['english']] + [d['english'] for d in distractors]
            random.shuffle(opts)
            item['options'] = opts
        else:
            item['options'] = []
        prepared.append(item)

    return jsonify({
        'empty': False,
        'mode': mode,
        'words': prepared,
        'total_in_pool': len(pool),
        'counts': counts
    })


@app.route('/api/quiz/update-level', methods=['POST'])
def update_word_level():
    data = request.json or {}
    word_id = data.get('id')
    is_correct = data.get('is_correct', False)
    mode = str(data.get('mode', '1'))

    words = read_vocab()
    updated_word = None
    for w in words:
        if w.get('id') == word_id:
            if is_correct:
                if mode == 'hell':
                    w['wrong_count'] = max(0, w.get('wrong_count', 0) - 1)
                else:
                    w['level'] = min(6, w.get('level', 1) + 1)
            else:
                w['wrong_count'] = w.get('wrong_count', 0) + 1
                w['level'] = 1
            updated_word = w
            break
    save_vocab(words)
    return jsonify({'success': True, 'word': updated_word})


@app.route('/api/notes', methods=['GET', 'POST'])
def handle_notes():
    if request.method == 'POST':
        content = request.json.get('content', '')
        with open(NOTES_PATH, 'w', encoding='utf-8') as f:
            f.write(content)
        return jsonify({'success': True})
    content = ""
    if os.path.exists(NOTES_PATH):
        with open(NOTES_PATH, 'r', encoding='utf-8') as f:
            content = f.read()
    return jsonify({'content': content})


# ====== GIAO DIỆN WEB UI (CHỈ GỒM 4 MỤC CHO RENDER) ======
@app.route('/')
def index():
    return render_template_string(r'''
<!DOCTYPE html>
<html lang="vi">
<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0">
    <title>English Learning Pro (Bản Web)</title>
    <link href="https://cdn.jsdelivr.net/npm/bootstrap@5.3.0/dist/css/bootstrap.min.css" rel="stylesheet">
    <link href="https://cdnjs.cloudflare.com/ajax/libs/font-awesome/6.4.0/css/all.min.css" rel="stylesheet">
    <style>
        :root {
            --bg-gradient: linear-gradient(135deg, #0f172a 0%, #1e293b 100%);
            --card-bg: rgba(30, 41, 59, 0.7);
            --accent-color: #38bdf8;
        }
        body {
            background: var(--bg-gradient);
            color: #f8fafc;
            font-family: 'Segoe UI', Tahoma, Geneva, Verdana, sans-serif;
            min-height: 100vh;
            padding-bottom: 40px;
        }
        .glass-card {
            background: var(--card-bg);
            backdrop-filter: blur(12px);
            border: 1px solid rgba(255, 255, 255, 0.1);
            border-radius: 16px;
            box-shadow: 0 8px 32px 0 rgba(0, 0, 0, 0.37);
        }
        .nav-pills .nav-link {
            color: #94a3b8;
            font-weight: 600;
            border-radius: 12px;
            padding: 10px 18px;
            transition: all 0.3s ease;
        }
        .nav-pills .nav-link.active {
            background: #0284c7;
            color: white;
            box-shadow: 0 4px 15px rgba(2, 132, 199, 0.4);
        }
        .btn-custom {
            background: linear-gradient(135deg, #38bdf8 0%, #0284c7 100%);
            border: none;
            color: white;
            font-weight: 600;
            border-radius: 10px;
        }
        .btn-custom:hover { opacity: 0.9; color: white; }
        .level-badge { font-size: 0.85rem; padding: 5px 12px; border-radius: 20px; font-weight: bold; }
        .level-1 { background: #ef4444; color: white; }
        .level-2 { background: #f97316; color: white; }
        .level-3 { background: #eab308; color: #ffffff !important; }
        .level-4 { background: #06b6d4; color: white; }
        .level-5 { background: #3b82f6; color: white; }
        .level-6 { background: #22c55e; color: white; }
        .level-hell { background: #991b1b; border: 1px solid #f87171; color: #fecaca; }
        .text-muted, small, .small, label, .form-text { color: #cbd5e1 !important; }
        .quiz-card-option {
            background: rgba(51, 65, 85, 0.8);
            border: 2px solid transparent;
            border-radius: 12px;
            padding: 15px;
            cursor: pointer;
            transition: all 0.2s;
            font-size: 1.05rem;
        }
        .quiz-card-option:hover { border-color: var(--accent-color); transform: translateY(-2px); }
        .hint-text {
            font-family: 'Consolas', monospace;
            font-size: 1.8rem;
            letter-spacing: 6px;
            color: #38bdf8;
            background: rgba(15, 23, 42, 0.6);
            padding: 10px 20px;
            border-radius: 10px;
            display: inline-block;
        }
        textarea.notes-editor {
            background: #0f172a;
            color: #e2e8f0;
            border: 1px solid #334155;
            border-radius: 12px;
            font-family: 'Consolas', 'Courier New', monospace;
            padding: 15px;
            font-size: 1rem;
            line-height: 1.6;
        }
        .mode-btn.active {
            transform: translateY(-2px);
            box-shadow: 0 0 12px rgba(56, 189, 248, 0.6);
        }
    </style>
</head>
<body>
    <div class="container py-4">
        <div class="d-flex justify-content-between align-items-center mb-4 flex-wrap gap-2">
            <h2><i class="fa-solid fa-graduation-cap text-info me-2"></i>English Learning Pro</h2>
            <div class="d-flex align-items-center gap-3 flex-wrap">
                <div class="d-flex align-items-center bg-dark px-3 py-1 rounded border border-secondary">
                    <i class="fa-solid fa-gauge-high text-info me-2"></i>
                    <label for="speech-rate" class="small me-2 mb-0 text-light">Tốc độ nghe:</label>
                    <input type="range" id="speech-rate" min="0.5" max="1.5" step="0.1" value="0.9"
                           style="width: 100px;"
                           oninput="document.getElementById('rate-val').innerText = this.value + 'x'">
                    <span id="rate-val" class="badge bg-info text-dark ms-2">0.9x</span>
                </div>
                <span class="badge bg-secondary" id="total-words-badge">0 từ vựng</span>
            </div>
        </div>

        <ul class="nav nav-pills mb-4 glass-card p-2 justify-content-center flex-wrap gap-1" id="mainTab" role="tablist">
            <li class="nav-item">
                <button class="nav-link active" id="add-tab" data-bs-toggle="pill" data-bs-target="#tab-add">
                    <i class="fa-solid fa-plus me-2"></i>1. Thêm & Tra Từ
                </button>
            </li>
            <li class="nav-item">
                <button class="nav-link" id="list-tab" data-bs-toggle="pill" data-bs-target="#tab-list" onclick="loadVocabList()">
                    <i class="fa-solid fa-list me-2"></i>2. Danh Sách Từ
                </button>
            </li>
            <li class="nav-item">
                <button class="nav-link" id="quiz-tab" data-bs-toggle="pill" data-bs-target="#tab-quiz" onclick="selectQuizMode(currentQuizMode)">
                    <i class="fa-solid fa-brain me-2"></i>3. Kiểm Tra 6 Cấp Độ
                </button>
            </li>
            <li class="nav-item">
                <button class="nav-link" id="notes-tab" data-bs-toggle="pill" data-bs-target="#tab-notes" onclick="loadNotes()">
                    <i class="fa-solid fa-book-bookmark me-2"></i>4. Ghi Chú Ngữ Pháp
                </button>
            </li>
        </ul>

        <div class="tab-content">
            <!-- TAB 1: THÊM TỪ -->
            <div class="tab-pane fade show active" id="tab-add">
                <div class="row justify-content-center">
                    <div class="col-md-7">
                        <div class="glass-card p-4">
                            <h4 class="mb-3 text-info"><i class="fa-solid fa-magnifying-glass-plus me-2"></i>Thêm từ & Dịch tự động</h4>
                            <form id="form-add-word" onsubmit="handleAddWord(event)">
                                <div class="mb-3">
                                    <label class="form-label">Từ Tiếng Anh:</label>
                                    <div class="input-group">
                                        <input type="text" id="input-en" class="form-control form-control-lg bg-dark text-white border-secondary" placeholder="Ví dụ: distribution..." required oninput="autoTranslate()">
                                        <button class="btn btn-outline-info" type="button" onclick="autoTranslate()">
                                            <i class="fa-solid fa-language"></i> Dịch Chuẩn Ngữ Pháp
                                        </button>
                                    </div>
                                    <small class="text-muted" id="translate-status"></small>
                                </div>
                                <div class="mb-4">
                                    <label class="form-label">Nghĩa Tiếng Việt (Tự động chuẩn hóa hậu tố):</label>
                                    <input type="text" id="input-vi" class="form-control form-control-lg bg-dark text-white border-secondary" placeholder="Nghĩa tiếng Việt..." required>
                                </div>
                                <button type="submit" class="btn btn-custom btn-lg w-100">
                                    <i class="fa-solid fa-download me-2"></i>Lưu Vào Bộ Từ Vựng
                                </button>
                            </form>
                        </div>
                    </div>
                </div>
            </div>

            <!-- TAB 2: DANH SÁCH TỪ -->
            <div class="tab-pane fade" id="tab-list">
                <div class="glass-card p-4">
                    <div class="d-flex justify-content-between align-items-center mb-3 flex-wrap gap-2">
                        <h4 class="text-info mb-0"><i class="fa-solid fa-clock-rotate-left me-2"></i>Danh Sách Từ Vựng Đã Nhập</h4>
                        <div class="d-flex align-items-center">
                            <label class="me-2 mb-0 text-light small fw-bold">Sắp xếp theo:</label>
                            <select id="sort-select" class="form-select bg-dark text-light border-secondary" style="width: 240px;" onchange="loadVocabList()">
                                <option value="date_desc">📅 Mới nhất (Ngày)</option>
                                <option value="date_asc">📅 Cũ nhất (Ngày)</option>
                                <option value="level_asc">📈 Cấp độ: Thấp → Cao</option>
                                <option value="level_desc">📉 Cấp độ: Cao → Thấp</option>
                                <option value="wrong_desc">🔥 Hay sai nhất (Địa ngục)</option>
                            </select>
                        </div>
                    </div>
                    <div class="table-responsive">
                        <table class="table table-dark table-hover align-middle">
                            <thead>
                                <tr>
                                    <th>STT</th><th>English</th><th>Nghe</th><th>Từ Loại</th><th>Nghĩa Tiếng Việt</th>
                                    <th>Cấp độ thuộc</th><th>Số lần sai</th><th>Ngày tạo</th><th>Thao tác</th>
                                </tr>
                            </thead>
                            <tbody id="vocab-table-body"></tbody>
                        </table>
                    </div>
                </div>
            </div>

            <!-- TAB 3: KIỂM TRA 10 TỪ CÙNG CẤP & ĐỊA NGỤC -->
            <div class="tab-pane fade" id="tab-quiz">
                <div class="row justify-content-center">
                    <div class="col-md-10">
                        <div class="glass-card p-3 mb-3 text-center">
                            <div class="mb-2 small text-info fw-bold">Chọn cấp độ để lấy tối đa 10 từ ôn trước khi Test:</div>
                            <div class="d-flex flex-wrap justify-content-center gap-2" id="quiz-mode-buttons">
                                <button class="btn btn-sm level-1 mode-btn" data-mode="1" onclick="selectQuizMode('1')">Cấp 1 (<span id="cnt-1">0</span>)</button>
                                <button class="btn btn-sm level-2 mode-btn" data-mode="2" onclick="selectQuizMode('2')">Cấp 2 (<span id="cnt-2">0</span>)</button>
                                <button class="btn btn-sm level-3 mode-btn" data-mode="3" onclick="selectQuizMode('3')">Cấp 3 (<span id="cnt-3">0</span>)</button>
                                <button class="btn btn-sm level-4 mode-btn" data-mode="4" onclick="selectQuizMode('4')">Cấp 4 (<span id="cnt-4">0</span>)</button>
                                <button class="btn btn-sm level-5 mode-btn" data-mode="5" onclick="selectQuizMode('5')">Cấp 5 (<span id="cnt-5">0</span>)</button>
                                <button class="btn btn-sm level-6 mode-btn" data-mode="6" onclick="selectQuizMode('6')">Cấp 6 (<span id="cnt-6">0</span>)</button>
                                <button class="btn btn-sm level-hell mode-btn" data-mode="hell" onclick="selectQuizMode('hell')">🔥 Địa Ngục (<span id="cnt-hell">0</span>)</button>
                            </div>
                        </div>

                        <div class="glass-card p-4 text-center" id="quiz-container">
                            <p class="mb-0">⏳ Đang tải danh sách ôn tập...</p>
                        </div>
                    </div>
                </div>
            </div>

            <!-- TAB 4: GHI CHÚ -->
            <div class="tab-pane fade" id="tab-notes">
                <div class="glass-card p-4">
                    <div class="d-flex justify-content-between align-items-center mb-3">
                        <h4 class="text-info"><i class="fa-solid fa-pen-to-square me-2"></i>Sổ Tay Ghi Chú Ngữ Pháp Chép Tay</h4>
                        <button class="btn btn-custom" onclick="saveNotes()"><i class="fa-solid fa-floppy-disk me-2"></i>Lưu Ghi Chú</button>
                    </div>
                    <textarea id="notes-content" class="form-control notes-editor" rows="16" placeholder="Ghi chép công thức, cấu trúc ngữ pháp tại đây..."></textarea>
                    <div class="text-end mt-2"><small class="text-success" id="notes-status"></small></div>
                </div>
            </div>
        </div>
    </div>

    <script src="https://cdn.jsdelivr.net/npm/bootstrap@5.3.0/dist/js/bootstrap.bundle.min.js"></script>
    <script>
        let translateTimeout = null;
        let currentQuizMode = '1';
        let quizBatch = [];
        let quizIndex = 0;
        let quizScore = 0;
        let currentQuiz = null;

        document.addEventListener("DOMContentLoaded", function () {
            loadVocabList();
        });

        function speakText(text) {
            if (!('speechSynthesis' in window)) {
                alert('Trình duyệt không hỗ trợ đọc giọng nói.');
                return;
            }
            window.speechSynthesis.cancel();
            const utter = new SpeechSynthesisUtterance(text);
            utter.lang = 'en-US';
            const rateEl = document.getElementById('speech-rate');
            utter.rate = rateEl ? parseFloat(rateEl.value) : 0.9;
            window.speechSynthesis.speak(utter);
        }

        function escapeHtml(str) {
            return String(str || '').replaceAll('\\', '\\\\').replaceAll("'", "\\'");
        }

        function generateHint(word, percent) {
            let chars = word.split('');
            let letterIndices = [];
            chars.forEach((c, i) => { if (/[a-zA-Z]/.test(c)) letterIndices.push(i); });
            let revealCount = Math.round(letterIndices.length * percent);
            if (percent > 0 && revealCount === 0 && letterIndices.length > 0) revealCount = 1;
            let shuffled = [...letterIndices].sort(() => 0.5 - Math.random());
            let revealedIndices = new Set(shuffled.slice(0, revealCount));
            return chars.map((c, i) => !/[a-zA-Z]/.test(c) ? c : (revealedIndices.has(i) ? c : '_')).join(' ');
        }

        function autoTranslate() {
            clearTimeout(translateTimeout);
            const enText = document.getElementById('input-en').value.trim();
            const statusEl = document.getElementById('translate-status');
            if (!enText) { statusEl.innerText = ''; return; }
            statusEl.innerText = '⏳ Đang tra dịch & phân tích ngữ pháp...';
            translateTimeout = setTimeout(() => {
                fetch('/api/translate', {
                    method: 'POST', headers: {'Content-Type': 'application/json'},
                    body: JSON.stringify({english: enText})
                })
                .then(res => res.json())
                .then(data => {
                    if (data.vietnamese) {
                        document.getElementById('input-vi').value = data.vietnamese;
                        statusEl.innerText = `✅ Nghĩa gợi ý [${data.type || 'Từ vựng'}]: ${data.vietnamese}`;
                    } else {
                        statusEl.innerText = '⚠️ Không tìm thấy nghĩa tự động, vui lòng tự nhập.';
                    }
                })
                .catch(() => { statusEl.innerText = '⚠️ Lỗi kết nối dịch tự động.'; });
            }, 600);
        }

        function handleAddWord(e) {
            e.preventDefault();
            const en = document.getElementById('input-en').value.trim();
            const vi = document.getElementById('input-vi').value.trim();
            fetch('/api/words', {
                method: 'POST', headers: {'Content-Type': 'application/json'},
                body: JSON.stringify({english: en, vietnamese: vi})
            })
            .then(res => res.json())
            .then(data => {
                if (data.success) {
                    document.getElementById('input-en').value = '';
                    document.getElementById('input-vi').value = '';
                    document.getElementById('translate-status').innerText = '';
                    loadVocabList();
                    alert(data.duplicate ? 'Từ này đã có sẵn trong danh sách!' : 'Thêm từ vựng mới thành công!');
                }
            });
        }

        function loadVocabList() {
            fetch('/api/words')
            .then(res => res.json())
            .then(words => {
                if (!Array.isArray(words)) words = [];
                document.getElementById('total-words-badge').innerText = words.length + ' từ vựng';
                const sortType = document.getElementById('sort-select')?.value || 'date_desc';
                if (sortType === 'date_desc') words.sort((a, b) => String(b.created_at || '').localeCompare(String(a.created_at || '')));
                else if (sortType === 'date_asc') words.sort((a, b) => String(a.created_at || '').localeCompare(String(b.created_at || '')));
                else if (sortType === 'level_asc') words.sort((a, b) => (a.level || 1) - (b.level || 1));
                else if (sortType === 'level_desc') words.sort((a, b) => (b.level || 1) - (a.level || 1));
                else if (sortType === 'wrong_desc') words.sort((a, b) => (b.wrong_count || 0) - (a.wrong_count || 0));

                const tbody = document.getElementById('vocab-table-body');
                tbody.innerHTML = '';
                words.forEach((w, index) => {
                    const wrong = w.wrong_count || 0;
                    const wrongBadge = wrong >= 2
                        ? `<span class="badge level-hell">🔥 ${wrong} lần</span>`
                        : `<span class="badge bg-secondary">${wrong}</span>`;
                    const enSafe = escapeHtml(w.english);
                    const tr = document.createElement('tr');
                    tr.innerHTML = `
                        <td>${index + 1}</td>
                        <td class="fw-bold text-info">${w.english || ''}</td>
                        <td>
                            <button class="btn btn-sm btn-outline-info" title="Nghe phát âm" onclick="speakText('${enSafe}')">
                                <i class="fa-solid fa-volume-high"></i>
                            </button>
                        </td>
                        <td><span class="badge bg-secondary">${w.type || 'Từ vựng'}</span></td>
                        <td>${w.vietnamese || ''}</td>
                        <td><span class="level-badge level-${w.level || 1}">Cấp ${w.level || 1} / 6</span></td>
                        <td>${wrongBadge}</td>
                        <td class="text-light small">${w.created_at || 'Mới đây'}</td>
                        <td><button class="btn btn-sm btn-outline-danger" onclick="deleteWord(${w.id})"><i class="fa-solid fa-trash"></i></button></td>
                    `;
                    tbody.appendChild(tr);
                });
            })
            .catch(err => {
                console.error("Lỗi tải danh sách từ:", err);
                document.getElementById('vocab-table-body').innerHTML =
                    '<tr><td colspan="9" class="text-center text-danger">Lỗi tải dữ liệu từ server!</td></tr>';
            });
        }

        function deleteWord(id) {
            if (confirm('Bạn có chắc muốn xóa từ này?')) {
                fetch('/api/words/' + id, { method: 'DELETE' }).then(() => loadVocabList());
            }
        }

        function selectQuizMode(mode) {
            currentQuizMode = String(mode);
            document.querySelectorAll('.mode-btn').forEach(btn => {
                btn.classList.toggle('active', btn.dataset.mode === currentQuizMode);
            });

            const container = document.getElementById('quiz-container');
            container.innerHTML = '<h4>⏳ Đang lấy 10 từ cùng cấp độ...</h4>';

            fetch(`/api/quiz/batch?mode=${currentQuizMode}`)
            .then(res => res.json())
            .then(data => {
                if (data.counts) {
                    ['1','2','3','4','5','6','hell'].forEach(k => {
                        const el = document.getElementById(`cnt-${k}`);
                        if (el) el.innerText = data.counts[k] || 0;
                    });
                }

                if (data.empty || !data.words || data.words.length === 0) {
                    const msg = currentQuizMode === 'hell'
                        ? '🎉 Tuyệt vời! Hiện không có từ nào trong Cấp Địa Ngục (chưa có từ nào sai từ 2 lần trở lên).'
                        : `📚 Hiện không có từ nào ở Cấp ${currentQuizMode}. Hãy chọn cấp độ khác nhé!`;
                    container.innerHTML = `<h5 class="my-4">${msg}</h5>`;
                    return;
                }

                quizBatch = data.words;
                renderBatchPreview();
            });
        }

        function renderBatchPreview() {
            const container = document.getElementById('quiz-container');
            const title = currentQuizMode === 'hell'
                ? `<span class="text-danger">🔥 CẤP ĐỊA NGỤC (${quizBatch.length} từ dễ sai nhất)</span>`
                : `<span class="text-info">Ôn Trước ${quizBatch.length} Từ - Cấp ${currentQuizMode} / 6</span>`;

            const rows = quizBatch.map((w, i) => `
                <tr>
                    <td>${i + 1}</td>
                    <td class="fw-bold text-info text-start">${w.english}</td>
                    <td>
                        <button class="btn btn-sm btn-outline-info" onclick="speakText('${escapeHtml(w.english)}')">
                            <i class="fa-solid fa-volume-high"></i>
                        </button>
                    </td>
                    <td class="text-warning text-start">${w.vietnamese}</td>
                    <td>${(w.wrong_count || 0) >= 2 ? `<span class="badge level-hell">Sai ${w.wrong_count} lần</span>` : `<span class="badge bg-secondary">${w.wrong_count || 0}</span>`}</td>
                </tr>`).join('');

            container.innerHTML = `
                <h4 class="mb-2">${title}</h4>
                <p class="small mb-3">Xem qua và bấm nghe phát âm 10 từ dưới đây trước khi nhấn <strong>Bắt Đầu Test</strong>.</p>
                <div class="table-responsive mb-4">
                    <table class="table table-dark table-sm align-middle mb-0">
                        <thead><tr><th>#</th><th class="text-start">English</th><th>Nghe</th><th class="text-start">Nghĩa Tiếng Việt</th><th>Lần sai</th></tr></thead>
                        <tbody>${rows}</tbody>
                    </table>
                </div>
                <div class="d-flex justify-content-center gap-3 flex-wrap">
                    <button class="btn btn-outline-light" onclick="selectQuizMode('${currentQuizMode}')">
                        <i class="fa-solid fa-shuffle me-1"></i> Đổi 10 Từ Khác
                    </button>
                    <button class="btn btn-custom btn-lg px-5" onclick="startBatchTest()">
                        <i class="fa-solid fa-play me-2"></i> Bắt Đầu Test ${quizBatch.length} Từ Này
                    </button>
                </div>
            `;
        }

        function startBatchTest() {
            quizIndex = 0;
            quizScore = 0;
            quizBatch = [...quizBatch].sort(() => 0.5 - Math.random());
            renderCurrentQuestion();
        }

        function renderCurrentQuestion() {
            const container = document.getElementById('quiz-container');
            if (quizIndex >= quizBatch.length) {
                container.innerHTML = `
                    <div class="text-success mb-3"><i class="fa-solid fa-trophy fa-4x"></i></div>
                    <h2>HOÀN THÀNH ĐỢT TEST!</h2>
                    <p class="fs-4 my-3">Kết quả: <strong class="text-warning">${quizScore} / ${quizBatch.length}</strong> câu đúng</p>
                    <div class="d-flex justify-content-center gap-3 mt-4">
                        <button class="btn btn-outline-info btn-lg" onclick="renderBatchPreview()">Ôn Lại 10 Từ Này</button>
                        <button class="btn btn-custom btn-lg" onclick="selectQuizMode('${currentQuizMode}')">Làm Đợt 10 Từ Mới</button>
                    </div>
                `;
                return;
            }

            currentQuiz = quizBatch[quizIndex];
            const progressHtml = `<div class="d-flex justify-content-between align-items-center mb-3">
                <span class="badge bg-secondary">Câu ${quizIndex + 1} / ${quizBatch.length}</span>
                <span class="level-badge ${currentQuizMode === 'hell' ? 'level-hell' : 'level-' + currentQuizMode}">
                    ${currentQuizMode === 'hell' ? '🔥 CẤP ĐỊA NGỤC' : 'CẤP ' + currentQuizMode + ' / 6'}
                </span>
            </div>`;

            let html = progressHtml;
            if (currentQuizMode === '1') {
                html += `<h3 class="mb-4">Từ: <span class="text-info">${currentQuiz.english}</span>
                    <button class="btn btn-sm btn-outline-info ms-2" onclick="speakText('${escapeHtml(currentQuiz.english)}')"><i class="fa-solid fa-volume-high"></i></button>
                    có nghĩa là gì?</h3>`;
                html += `<div class="row g-3">` + currentQuiz.options.map(opt =>
                    `<div class="col-md-6"><div class="quiz-card-option" onclick="checkChoice('${escapeHtml(opt)}')">${opt}</div></div>`).join('') + `</div>`;
            } else if (currentQuizMode === '2') {
                html += `<h3 class="mb-4">Nghĩa: <span class="text-warning">${currentQuiz.vietnamese}</span> ứng với từ Tiếng Anh nào?</h3>`;
                html += `<div class="row g-3">` + currentQuiz.options.map(opt =>
                    `<div class="col-md-6"><div class="quiz-card-option" onclick="checkChoice('${escapeHtml(opt)}')">${opt}</div></div>`).join('') + `</div>`;
            } else {
                if (currentQuizMode === '3') {
                    html += `<h3 class="mb-3">Điền nghĩa Tiếng Việt cho từ: <span class="text-info">${currentQuiz.english}</span>
                        <button class="btn btn-sm btn-outline-info ms-2" onclick="speakText('${escapeHtml(currentQuiz.english)}')"><i class="fa-solid fa-volume-high"></i></button></h3>`;
                } else {
                    html += `<h3 class="mb-2">Nghĩa: <span class="text-warning">${currentQuiz.vietnamese}</span></h3>`;
                    if (currentQuizMode === '4') html += `<p class="text-light small">Gợi ý 50% chữ cái:</p><div class="hint-text mb-4">${generateHint(currentQuiz.english, 0.5)}</div>`;
                    if (currentQuizMode === '5') html += `<p class="text-light small">Gợi ý 20% chữ cái:</p><div class="hint-text mb-4">${generateHint(currentQuiz.english, 0.2)}</div>`;
                    if (currentQuizMode === '6') html += `<p class="text-danger fw-bold mb-4">CẤP 6: Không gợi ý chữ cái</p>`;
                    if (currentQuizMode === 'hell') html += `<p class="text-danger fw-bold mb-4">🔥 ĐỊA NGỤC: Tự gõ chính xác 100% (Sai ${currentQuiz.wrong_count || 0} lần)</p>`;
                }
                html += `<div class="col-md-8 mx-auto mt-3">
                    <input type="text" id="quiz-input" class="form-control form-control-lg text-center bg-dark text-white mb-3" placeholder="Nhập câu trả lời..." onkeydown="if(event.key==='Enter') checkTyping()">
                    <button class="btn btn-custom btn-lg w-100" onclick="checkTyping()">Trả Lời</button>
                </div>`;
            }

            container.innerHTML = html;
            if (document.getElementById('quiz-input')) document.getElementById('quiz-input').focus();
        }

        function checkChoice(userAnswer) {
            const ok = currentQuizMode === '1'
                ? userAnswer.trim().toLowerCase() === currentQuiz.vietnamese.trim().toLowerCase()
                : userAnswer.trim().toLowerCase() === currentQuiz.english.trim().toLowerCase();
            handleResult(ok);
        }

        function checkTyping() {
            const val = document.getElementById('quiz-input').value.trim().toLowerCase();
            const ok = currentQuizMode === '3'
                ? val === currentQuiz.vietnamese.trim().toLowerCase()
                : val === currentQuiz.english.trim().toLowerCase();
            handleResult(ok);
        }

        function handleResult(isCorrect) {
            const container = document.getElementById('quiz-container');
            if (isCorrect) quizScore++;

            fetch('/api/quiz/update-level', {
                method: 'POST',
                headers: {'Content-Type': 'application/json'},
                body: JSON.stringify({
                    id: currentQuiz.id,
                    is_correct: isCorrect,
                    mode: currentQuizMode
                })
            })
            .then(res => res.json())
            .then(data => {
                fetch(`/api/quiz/batch?mode=${currentQuizMode}`)
                    .then(r => r.json())
                    .then(b => {
                        if (b.counts) {
                            ['1','2','3','4','5','6','hell'].forEach(k => {
                                const el = document.getElementById(`cnt-${k}`);
                                if (el) el.innerText = b.counts[k] || 0;
                            });
                        }
                    });

                const newLevel = data.word ? data.word.level : Math.min(6, (currentQuiz.level || 1) + 1);
                const newWrong = data.word ? data.word.wrong_count : (currentQuiz.wrong_count || 0);

                if (isCorrect) {
                    const msg = currentQuizMode === 'hell'
                        ? `Số lần sai giảm còn <strong>${newWrong}</strong> (Cấp hiện tại: <strong>${newLevel} / 6</strong>)!`
                        : `Từ vựng đã tăng lên <strong>Cấp ${newLevel} / 6</strong>!`;
                    container.innerHTML = `<div class="text-success mb-3"><i class="fa-solid fa-circle-check fa-4x"></i></div>
                        <h2>CHÍNH XÁC! 🎉</h2><p class="fs-5">${msg}</p>`;
                    setTimeout(() => { quizIndex++; renderCurrentQuestion(); }, 1300);
                } else {
                    container.innerHTML = `<div class="text-danger mb-3"><i class="fa-solid fa-circle-xmark fa-4x"></i></div>
                        <h2>CHƯA CHÍNH XÁC! ❌</h2>
                        <div class="my-3 p-3 bg-dark rounded border border-danger">
                            <p class="fs-4 mb-1 text-info fw-bold">${currentQuiz.english}
                                <button class="btn btn-sm btn-outline-info ms-2" onclick="speakText('${escapeHtml(currentQuiz.english)}')"><i class="fa-solid fa-volume-high"></i></button>
                            </p>
                            <p class="fs-5 mb-0 text-warning">👉 ${currentQuiz.vietnamese}</p>
                        </div>
                        <p class="small text-danger">Đã cộng +1 lần sai (Hiện tại sai ${newWrong} lần).</p>
                        <button class="btn btn-custom btn-lg px-5" onclick="quizIndex++; renderCurrentQuestion();">Câu Tiếp Theo <i class="fa-solid fa-arrow-right ms-2"></i></button>`;
                }
            })
            .catch(() => {
                quizIndex++;
                renderCurrentQuestion();
            });
        }

        function loadNotes() {
            fetch('/api/notes').then(res => res.json()).then(data => {
                document.getElementById('notes-content').value = data.content || '';
            });
        }

        function saveNotes() {
            const content = document.getElementById('notes-content').value;
            fetch('/api/notes', {
                method: 'POST', headers: {'Content-Type': 'application/json'},
                body: JSON.stringify({content: content})
            }).then(() => {
                const status = document.getElementById('notes-status');
                status.innerText = '✓ Đã lưu ghi chú thành công!';
                setTimeout(() => status.innerText = '', 3000);
            });
        }
    </script>
</body>
</html>
    ''')


if __name__ == '__main__':
    port = int(os.environ.get("PORT", 5000))
    app.run(host='0.0.0.0', port=port)
