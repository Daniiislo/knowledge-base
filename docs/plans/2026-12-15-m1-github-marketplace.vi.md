# Plan triển khai mốc 1: GitHub marketplace cho Codex và Claude Code

> Bản tiếng Việt để đọc và góp ý. [Bản tiếng Anh là tài liệu chuẩn](2026-12-15-m1-github-marketplace.md).

> Chỉ thực thi theo Superpowers `executing-plans` sau khi được duyệt triển khai; chỉ giao agent khác nếu được yêu cầu rõ. Checklist này không cấp quyền cài đặt, phát hành hay đổi cài đặt.

**Mục tiêu:** Cài `kb` từ GitHub private và gọi `about` trong dự án kiểm thử đã được duyệt trên cả hai host.  
**Kiến trúc:** Hai cặp catalog/manifest theo chuẩn từng host, một repo, một skill văn bản dùng chung. Hai bài nghiệm thu riêng trong cùng một mốc.  
**Đặc tả:** [Spec mốc 1](../specs/2026-12-15-m1-github-marketplace-design.vi.md).  
**Công cụ:** GitHub, Git, Windows PowerShell, Codex CLI, Claude Code và metadata JSON/Markdown/YAML.

## File sẽ tạo

| Đường dẫn | Công việc |
| --- | --- |
| `.agents/plugins/marketplace.json` | Catalog Codex tên `knowledge-base`, một mục trỏ vào package trong bản checkout từ GitHub. |
| `.claude-plugin/marketplace.json` | Catalog Claude Code, cùng tên và cùng mục plugin nhưng dùng schema khác. |
| `plugins/kb/.codex-plugin/plugin.json` | Manifest Codex: `kb`, `0.1.0`, trỏ tới `./skills/`. |
| `plugins/kb/.claude-plugin/plugin.json` | Manifest Claude Code: `kb`, cùng phiên bản, dùng thư mục skill mặc định. |
| `plugins/kb/skills/about/SKILL.md` | Nội dung chuẩn, metadata gọi thủ công cho Claude và chỉ dẫn không gọi công cụ. |
| `plugins/kb/skills/about/agents/openai.yaml` | Chính sách gọi thủ công của Codex: `allow_implicit_invocation: false`. |
| `README.md` | Cách cài ở từng host, phạm vi, quyền Git private, cách gọi, xử lý lỗi và gỡ đúng mục. |

Tách dự án kiểm thử đã được duyệt khỏi repo phân phối, không đưa cấu hình hay dữ liệu của nó vào diff. Không thêm `init`, trình đọc code, hook, file thực thi hoặc bản sao skill.

## Các rủi ro cần kiểm tra

- Hai catalog phải trỏ tới đúng một thư mục đang tồn tại, không phụ thuộc thư mục hiện hành. JSON đúng schema chưa đủ chứng minh đường dẫn đúng.
- Tên plugin và phiên bản trong hai manifest phải khớp. Catalog cũ, cache plugin cũ hay skill độc lập trùng tên `about` không được dùng làm bằng chứng.
- Phải thấy cả Codex và Claude Code load đúng skill dùng chung và gọi chủ động. Không yêu cầu hai host dùng cùng cú pháp, cũng không dùng câu trả lời của prompt thường làm bằng chứng.
- Xác minh phạm vi cài Codex trước. Bài test Claude Code chỉ cài local cho dự án kiểm thử đã được duyệt. Không host nào cần đọc hay chuyển nội dung project cho bài test này.
- Quyền GitHub private và tài khoản chạy host là hai điều kiện khác nhau. Kiểm tra cả hai. Không đổi repo sang public hoặc thay luồng GitHub bằng đường dẫn local.

## Việc 1: Kiểm tra điều kiện và phạm vi

- [ ] Xác nhận đã được duyệt triển khai và biết phạm vi được phép. Tại thư mục gốc của repo phân phối, chạy `git status --short --branch`, `git remote get-url origin`, `git log -1 --oneline`; giữ nguyên mọi thay đổi không liên quan.
- [ ] Chạy lại `codex --version` và `codex login status`. Ghi phiên bản thực tế. Kiểm tra `codex plugin marketplace add --help` và `codex plugin add --help` trước khi dùng lệnh bên dưới.
- [ ] Kiểm tra phương thức Git đã duyệt bằng `git ls-remote` tới origin private, không yêu cầu nhập tương tác trong terminal thử. Chỉ ghi đạt/không đạt, không ghi thông tin xác thực. Kết quả này chưa chứng minh host kéo được repo.
- [ ] Xác nhận phạm vi trước khi ghi cấu hình host. Nếu cần để tránh bật ở nơi khác, dùng profile riêng đã được duyệt cho Codex. Không sao chép file xác thực sang profile đó; để người có quyền tự đăng nhập nếu cần. Nếu cần trust dự án kiểm thử đã được duyệt hay phải bật ở cấp người dùng, dừng xin duyệt thay vì tự thay đổi.
- [ ] Theo dõi Claude Code riêng. Nếu thiếu tài khoản được phép hoặc CLI chạy được, ghi bài kiểm thử đang bị chặn. Cần phê duyệt riêng để cài hoặc sửa host. Codex không phải chờ.

## Việc 2: Đóng gói và kiểm tra

- [ ] Đặt tiêu chí test trước: hai catalog parse được, đúng tên, hai path nằm trong repo phân phối, hai manifest tồn tại và cùng phiên bản, có đúng một skill dùng chung và chính sách Codex, không có file lạ hay đường dẫn vượt phạm vi. Chạy khi chưa tạo file để xác nhận check báo thiếu.
- [ ] Tạo hai catalog/manifest. Codex dùng object `source` có `source: local` và `path: ./plugins/kb` (local trong bản snapshot kéo từ Git), `category: Productivity`, chính sách `AVAILABLE` / `ON_INSTALL`. Catalog Claude trỏ bằng chuỗi tương đối `./plugins/kb` và khai báo chủ catalog. Không lặp phiên bản trong catalog.
- [ ] Tạo đúng một skill `about`: `name: about`, `description: Show what the Knowledge Base plugin provides.`, frontmatter Claude `disable-model-invocation: true`. Thêm chính sách Codex trong `agents/openai.yaml`. Hướng dẫn skill nói `Knowledge Base (kb)` và bản này không tạo KB; không đọc file dự án hay dùng công cụ.
- [ ] Dùng PowerShell `ConvertFrom-Json` để parse manifest và chạy check tính nhất quán. Soát YAML, câu trả lời dự kiến và danh sách file cho phép. Chạy `git ls-files --cached --others --exclude-standard -- plugins/kb` để xác nhận Git thấy đủ file.
- [ ] Khi Claude Code CLI dùng được, chạy `claude plugin validate .` và `claude plugin validate ./plugins/kb`. Nếu chưa có CLI, ghi chờ bài validate của host; check PowerShell không thay thế được. Bài test thử từ local phải ghi rõ là local.

## Việc 3: Viết README và đưa bản cần test lên GitHub private

- [ ] Viết README mô tả cài GitHub hai bước ở từng host, selector tương ứng, quyền Git private, scope dự kiến, gọi skill, xử lý xung đột và gỡ đúng mục. Không hứa Codex không đổi cấu hình user hoặc đoán tên selector được hiển thị.
- [ ] Soát toàn bộ diff: chỉ file được phép, đúng định danh package, không secret, không có lệnh đọc source hay đầu ra lạ. Chạy `git diff --check`; sau khi được phép stage, chạy `git diff --cached --check` và xem các path đã stage.
- [ ] Xin duyệt rõ commit và push lên ref được chỉ định trong repo private hiện có. Tên commit gợi ý: `feat(plugin): package kb for Codex and Claude Code`. Không đổi setting repo, tạo tag hay release.
- [ ] Chạy `git ls-remote --exit-code origin refs/heads/<approved-branch>` để xác minh đúng ref và SHA. Ghi lại SHA. Dùng catalog mới hoặc đã xác minh đúng ref đó. Nếu branch chạy sang commit khác khi test, xác định revision thực tế rồi mới nghiệm thu.

## Việc 4: Nghiệm thu Codex CLI trong dự án kiểm thử đã được duyệt

- [ ] Ghi trạng thái Git của project và phạm vi profile/cấu hình Codex đã duyệt mà không đọc source. Kiểm tra các catalog/plugin đang có để loại trừ trường hợp plugin hoặc skill local cũ che kết quả. Không xóa hay sửa mục khác.
- [ ] Gán `$MarketplaceSource` bằng `owner/repo` hoặc Git URL đã được cấp quyền. Đăng ký ref rồi cài. Thay `<approved-branch>` bằng branch được phép và ghi exit code cùng scope thực tế. Dừng xin duyệt nếu cần scope rộng hơn.

```powershell
codex plugin marketplace add $MarketplaceSource --ref '<approved-branch>'
codex plugin marketplace list
codex plugin add kb@knowledge-base
codex plugin list
```

- [ ] Mở phiên Codex CLI mới trong dự án kiểm thử đã được duyệt, không dùng local override hay catalog dev. Dùng trình chọn skill để chọn đúng `about` thuộc plugin đã cài `kb`, rồi gọi thử. Ghi selector và kết quả. Câu trả lời giống dự kiến mà không chứng minh đã chọn skill thì không đạt. Không yêu cầu Codex khám phá repo.
- [ ] Kiểm tra lại trạng thái Git và phạm vi cấu hình. Không được phát sinh thay đổi source/KB. Chỉ giữ bản đã xác minh khi được phép ở scope đã duyệt và ghi cách mở lại trong hồ sơ kiểm thử. Nếu chỉ Codex đạt, báo **Codex đạt; Claude Code đang chờ; mốc 1 còn mở**.

## Việc 5: Nghiệm thu Claude Code trong dự án kiểm thử đã được duyệt

- [ ] Khi đã có tài khoản được phép và CLI chạy được, ghi `claude --version`, chạy các bước validate còn thiếu ở việc 2. Kiểm tra xung đột catalog/plugin và quyền truy cập trước khi thay đổi.
- [ ] Trên Claude Code, gán `$MarketplaceSource` bằng cùng nguồn GitHub đã được cấp quyền, thêm `#<approved-branch>` nếu bản cần test không nằm trên ref mặc định. Đăng ký nguồn và cài scope local của dự án kiểm thử.

```powershell
claude plugin marketplace add $MarketplaceSource
claude plugin install kb@knowledge-base --scope local
```

- [ ] Mở phiên dự án kiểm thử đã được duyệt mới, không dùng `--plugin-dir`. Trong `/plugin`, xác nhận plugin `kb@knowledge-base` và thành phần `about`. Gọi `/kb:about`; kiểm tra đúng câu trả lời và không thấy thao tác đọc/ghi project do skill.
- [ ] Xác nhận chỉ cấu hình local đã duyệt thay đổi. Chỉ giữ bản đã xác minh nếu được phép. Không gỡ đăng ký hay cache có từ trước.

## Việc 6: Ghi kết quả và chỉ đóng mốc sau khi cả hai đạt

- [ ] Ghi SHA, phiên bản host, nguồn cài, profile/scope, selector, kết quả gọi và thay đổi project được phép trên từng host. Không ghi token, dữ liệu dự án hay toàn bộ transcript.
- [ ] Áp dụng tiêu chí trong [spec mốc 1](../specs/2026-12-15-m1-github-marketplace-design.vi.md): P = nhất quán và validate gói, C = Codex cài từ GitHub và gọi skill, A = Claude Code cài từ GitHub và gọi skill. Host lỗi hoặc chưa dùng được vẫn là việc mở; check manifest không thay được test host.
- [ ] Nếu sửa gói dùng chung sau khi một host đã pass, test lại host bị ảnh hưởng trên revision mới trước khi kết thúc. Mốc này không làm scanner hay `init`.

## Ghi nhận kết quả triển khai

Ghi trạng thái mỗi host và bằng chứng đã lược bỏ thông tin riêng trong hồ sơ công việc. Không đưa tên dự án kiểm thử đã chọn, đường dẫn máy, trạng thái tài khoản hay ghi chú bàn giao cá nhân vào repo chung. Ghi revision kiểm thử và chỉ đóng mốc khi cả hai host đạt.
