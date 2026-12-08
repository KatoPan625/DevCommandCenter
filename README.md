# Dev Command Center

Dashboard chạy trên máy của bạn để xem và quản lý các dự án lập trình ở một chỗ:

- **Projects**: mỗi repo git là một thẻ, gồm:
  - branch, số file thay đổi, ahead/behind, commit gần nhất;
  - PR, issue và CI trên GitHub;
  - lần deploy gần nhất trên Vercel;
  - ghi chú, TODO, tag và link riêng của bạn;
  - nút ghim dự án hay dùng.
- **System**: CPU/RAM/ổ đĩa, Docker containers (start/stop/restart/logs), các port đang listen, và các script hay chạy.

Ứng dụng chỉ nghe trên `127.0.0.1`. Máy khác không truy cập được.

Công nghệ: Python + FastAPI (backend), HTML/CSS/JS thuần (frontend, không cần build).

---

## 1. Yêu cầu

| Thành phần | Bắt buộc? | Dùng cho |
|---|---|---|
| Windows 10/11 | Có | Đã kiểm trên Windows 11. Linux/macOS có thể chạy nhưng chưa test |
| Python 3.11+ (khuyên 3.13) | Có | Chạy ứng dụng |
| Git | Có | Đọc trạng thái repo |
| Docker Desktop | Không | Tab System → Docker |
| GitHub CLI (`gh`) | Không | PR, issue, CI trên thẻ dự án |
| Vercel CLI (`vercel`) | Không | Trạng thái deploy trên thẻ dự án |
| VS Code (lệnh `code`) | Không | Nút "VS Code" |

Thiếu công cụ nào thì phần tương ứng hiện "unavailable". Các phần khác vẫn chạy bình thường.

## 2. Cài đặt

```powershell
git clone https://github.com/KatoPan625/DevCommandCenter.git
cd DevCommandCenter
py -3.13 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
Copy-Item config.example.json config.json
```

Nếu máy không có lệnh `py`, thay bằng `python -m venv .venv`.

Sau đó mở `config.json` và sửa `scan_roots` thành các thư mục chứa dự án của bạn (xem mục 4).

### (Không bắt buộc) Bật GitHub và Vercel

```powershell
gh auth login       # đăng nhập GitHub CLI
vercel login        # đăng nhập Vercel CLI
```

- GitHub: dự án nào có remote `origin` trỏ tới `github.com` sẽ tự hiện PR, issue và CI.
- Vercel: dự án nào đã chạy `vercel link`, tức là có file `.vercel/project.json`, sẽ tự hiện deploy.

## 3. Chạy

```powershell
.\.venv\Scripts\python.exe -m app.main
```

Mở trình duyệt tại **http://127.0.0.1:8765**. Nhấn `Ctrl+C` trong cửa sổ terminal để tắt.

Mỗi lần khởi động lại server, hãy **tải lại trang** (F5). Lý do là mỗi lần chạy, server tạo một token bảo mật mới.

## 4. Cấu hình (`config.json`)

Có `config.json` thì ứng dụng đọc file đó. Không có thì nó đọc `config.example.json`. File `config.json` không được commit lên git.

```json
{
  "port": 8765,
  "scan_roots": ["D:\\Projects"],
  "scan_depth": 2,
  "git_timeout": 15,
  "fetch_timeout": 60,
  "docker_timeout": 30,
  "scripts": [
    {"id": "git-version", "name": "Git version", "cmd": ["git", "--version"], "cwd": ".", "timeout": 10}
  ]
}
```

| Khóa | Ý nghĩa |
|---|---|
| `port` | Cổng web (host luôn là 127.0.0.1) |
| `scan_roots` | Các thư mục để tìm repo git. Trong JSON, mỗi dấu `\` phải viết thành `\\` |
| `scan_depth` | Số cấp thư mục con được quét bên dưới mỗi root (mặc định 2) |
| `git_timeout`, `fetch_timeout`, `docker_timeout` | Thời gian chờ tối đa, tính bằng giây |
| `scripts` | Danh sách script hiện ở tab System (xem bên dưới) |

**Thêm script:** mỗi script là một object gồm:

| Trường | Ý nghĩa |
|---|---|
| `id` | Tên duy nhất |
| `name` | Tên hiển thị |
| `cmd` | Lệnh, **dạng mảng**: `["npm", "run", "build"]`, không phải `"npm run build"` |
| `cwd` | Thư mục chạy. Đường dẫn tương đối được tính từ thư mục gốc của ứng dụng |
| `timeout` | Thời gian chờ tối đa, tính bằng giây |

Ví dụ:

```json
{"id": "docmind-test", "name": "DocMind tests", "cmd": ["npm", "test"], "cwd": "D:\\Projects\\DocMind", "timeout": 300}
```

Cấu hình sai thì ứng dụng không khởi động và báo lỗi bắt đầu bằng `config: ...`. Sửa xong thì khởi động lại server.

## 5. Sử dụng

### Tab Projects (màn hình chính)

| Thao tác | Cách làm |
|---|---|
| Tìm dự án | Gõ vào ô **Search projects** |
| Chỉ xem dự án có thay đổi chưa commit | Tick **Only dirty** |
| Lọc theo tag | Bấm các chip tag phía trên lưới thẻ |
| Ghim dự án lên đầu | Bấm **☆** trên thẻ (bấm lại để bỏ ghim) |
| Thêm tag, link, ghi chú, TODO | Bấm **Edit**, rồi **Save** |
| Xem danh sách PR, issue, deploy | Bấm **Details** |
| Mở thư mục dự án | Bấm **VS Code** hoặc **Explorer** |
| `git fetch` tất cả repo | Bấm **Fetch all** (sau đó ahead/behind sẽ được cập nhật) |
| Cập nhật GitHub/Vercel ngay | Bấm **Refresh GitHub/Vercel** |

Ý nghĩa các ký hiệu trên thẻ:
- `clean`: không có thay đổi chưa commit. `N changed`: có N file thay đổi.
- `↑1 ↓2`: local đi trước remote 1 commit và đi sau remote 2 commit. `no upstream`: branch chưa có remote để theo dõi.
- `CI success` / `CI failure`: kết quả lần chạy GitHub Actions gần nhất. Bấm vào để mở trên GitHub.
- Vercel `ready` / `error` / `building`: trạng thái lần deploy gần nhất.

Ghi chú, TODO, tag, link và ghim được lưu trong `data/meta.json` trên máy bạn và không được commit. Nên sao lưu file này nếu bạn ghi chú nhiều.

### Tab System

- **System**: CPU tổng và từng nhân, RAM, dung lượng ổ đĩa, thời gian máy đã chạy.
- **Docker**: danh sách container. Nút **Start / Stop / Restart** chỉ bật khi phù hợp với trạng thái container. Nút **Logs** xem 200 dòng log cuối.
- **Ports**: các port đang listen, kèm PID và tên process. Có ô lọc.
- **Scripts**: bấm **Run** để chạy script trong config. Kết quả hiện exit code, thời gian chạy, stdout và stderr.

Chuyển tab bằng chuột, hoặc focus vào thanh tab rồi dùng phím ← → / Home / End.

### Tần suất tự cập nhật

| Dữ liệu | Chu kỳ |
|---|---|
| CPU/RAM | 3 giây |
| Docker, Ports | 10 giây |
| Repo | 30 giây |
| GitHub, Vercel | 3 phút (có cache, nút Refresh để lấy ngay) |

Trang tạm dừng cập nhật khi tab trình duyệt bị ẩn.

## 6. Xử lý sự cố

| Triệu chứng | Cách xử lý |
|---|---|
| Banner "Server restarted, reload page" | Server vừa khởi động lại, nhấn F5 |
| Khởi động báo lỗi bind cổng (`[Errno 10048]` trên Windows) | Cổng 8765 đang bị chiếm. Đổi `port` trong `config.json`, hoặc tắt server cũ |
| Không thấy dự án nào | Kiểm tra `scan_roots` và `scan_depth`. Repo nằm sâu hơn `scan_depth` cấp sẽ không được quét |
| Thẻ báo `dubious ownership` | Git không tin thư mục này. Chạy `git config --global --add safe.directory "<đường dẫn repo>"` nếu đó là repo của bạn |
| "GitHub unavailable: gh not authenticated" | Chạy `gh auth login` |
| "GitHub unavailable" hoặc "Vercel unavailable" vì không tìm thấy lệnh | Cài CLI tương ứng và kiểm tra nó có trong `PATH`, rồi khởi động lại server |
| Docker "unavailable" | Mở Docker Desktop và đợi nó chạy xong |
| Nút VS Code báo lỗi | Trong VS Code chạy lệnh *Shell Command: Install 'code' command in PATH*. Đường dẫn chứa ký tự `"%&|<>^!` bị từ chối để bảo mật |
| Repo mới không hiện GitHub ngay | Đợi lần quét repo kế tiếp (30 giây), rồi bấm Refresh GitHub/Vercel |

## 7. Chạy test

```powershell
.\.venv\Scripts\python.exe -m pytest -q
```

Test không gọi git, docker, gh hay vercel thật. Mọi lệnh đều được giả lập.

## 8. Cấu trúc thư mục

```
app/
  main.py        FastAPI app, route, middleware bảo mật
  config.py      đọc và kiểm tra config.json
  util.py        hàm chạy subprocess dùng chung (không dùng shell, có timeout)
  system.py      CPU/RAM/ổ đĩa/ports (psutil)
  gitrepos.py    quét repo, git status, fetch
  projects.py    nhận diện loại dự án
  github.py      PR/issue/CI qua gh CLI
  vercel_ctl.py  deploy qua vercel CLI
  meta.py        ghim, tag, link, ghi chú, TODO (data/meta.json)
  docker_ctl.py  Docker
  scripts.py     chạy script từ config
static/          index.html, app.js, style.css
tests/           pytest
docs/            BRIEF.md, BRIEF-v2.md (đặc tả thiết kế)
```

## 9. Bảo mật

- Server chỉ nghe trên `127.0.0.1`, và chỉ chấp nhận header `Host` là `127.0.0.1` hoặc `localhost`. Điều này chặn kiểu tấn công DNS rebinding.
- Mỗi lần khởi động, server tạo một token ngẫu nhiên. Mọi request `/api/*` phải gửi kèm token này trong header `X-DCC-Token`. Vì vậy trang web lạ không gọi được API.
- Server gửi header `X-Frame-Options: DENY` và `Content-Security-Policy: default-src 'self'; frame-ancestors 'none'`. Không có header CORS.
- Không dùng shell khi chạy lệnh. Script chỉ chạy được những gì bạn khai báo trong config.
- Repo trong `scan_roots` được coi là chỉ tin cậy một phần. Git được gọi với các thiết lập tắt mọi cơ chế mà repo có thể dùng để chạy lệnh:
  - fsmonitor;
  - hooks;
  - filter driver;
  - sshCommand;
  - credential helper.

  `vercel` chạy với `NoDefaultCurrentDirectoryInExePath=1`, để không thể chạy nhầm file `node.exe`/`node.cmd` nằm trong repo. Các cấu hình khác của repo vẫn được git đọc, nên **chỉ để trong `scan_roots` những code bạn sẽ tự mở**.
- URL remote có chứa mật khẩu hay token sẽ không bao giờ bị gửi ra trình duyệt.
- Script chạy với quyền của user hiện tại. Chỉ đưa vào `config.json` những lệnh bạn tin tưởng.
