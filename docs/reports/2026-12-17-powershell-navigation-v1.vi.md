# Báo cáo kiểm chứng điều hướng PowerShell tĩnh

Chỉ đọc .ps1 UTF-8 được phép, tối đa 256 KiB. Tool lập bản đồ hàm cấp ngoài đã đóng và lệnh dot-source độc lập với đường dẫn tĩnh theo mốc PSScriptRoot. Không chạy PowerShell, không nạp module và không lưu giá trị lệnh/chuỗi. Chỉ phát hiện gán trực tiếp hoặc gán danh sách biến nhìn thấy trước đó; cạnh tĩnh không nói giá trị khi chạy.

## Bằng chứng

- Fixture sáu đường dẫn cho bốn khai báo hàm và hai cạnh dot-source đúng tọa độ. Test tập trung kiểm tra comment/chuỗi, escape, nội suy, here-string, script blocks, stop-parsing, nối pipeline, block hỏng, ghi mốc thư mục, đường dẫn không hợp lệ, byte gốc và tệp .psd1 không được đọc.
- Graphify 0.9.130 ở chế độ code-only trên cùng sáu đường dẫn sinh 14 nút và 10 cạnh (năm contains, năm imports_from). KB có 10 nút/sáu cạnh (bốn contains, hai dot-source chính xác). Hai bên cùng nối Core.ps1 ở dòng 4. KB có thêm dạng PSScriptRoot có ngoặc ở dòng 5 và không nối đường dẫn phụ thuộc CWD ở dòng 6, dấu nháy đơn không mở rộng biến ở dòng 7, thoát repo ở dòng 10 và file Git không theo dõi ở dòng 11. Graphify xuất import ở bốn dòng này trong fixture.
- [PowerShell chính thức v7.4.7, phiên bản cố định](https://github.com/PowerShell/PowerShell/tree/3027638cc49c7ba2990588c70d3a123d02216294): bốn script được phép, hai liên kết dot-source đúng và sáu khai báo hàm. tools/findMissingNotices.ps1 tại 15:18 nối startNativeExecution.ps1, hàm script-scoped Start-NativeExecution tại 6:17. NamedPipeConnection/build.ps1 tại 50:17 nối doBuild.ps1, hàm DoBuild tại 8:10. Không chạy mã đã quét.
- Graph CI/Bash của repo Git mẫu giữ nguyên từng byte so với d8201c1 (SHA-256 23b5627a2a7e01e4b1a82629bef37e7324fe2fcb2a0b181f7d808d99b5d4b58a).

- Regression cuối: 128/128 trong 59,115 giây, gồm bốn test tập trung. Review độc lập đạt 16/16 ca kiểm tra và xác minh hai liên kết source cùng hai khai báo trên mẫu cố định. Hai lượt dựng graph bốn file công khai giống từng byte, có sáu khai báo, không bỏ file và không chẩn đoán.
