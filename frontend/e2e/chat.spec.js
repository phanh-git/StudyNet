// Kịch bản UI của trợ lý học tập (plan §3: UC-A KB2, UC-B KB3, UC-C) trên dữ liệu seed + corpus eval.
//   long@  : thành viên Big Data (tài liệu 3.3_HDFS.pdf do phuc@ upload)
//   an@    : KHÔNG thuộc Big Data, thuộc Software Engineering + Machine Learning
import { expect, test } from '@playwright/test';

const API = process.env.E2E_API_URL ?? 'http://localhost:8080/api';
const PASSWORD = '12345678';
const BIG_DATA = 'Big Data - Lưu trữ và xử lý dữ liệu lớn';
const SOFTWARE_ENGINEERING = 'Software Engineering - Nhập môn CNPM';
const SHOTS = 'e2e/screenshots';

async function apiLogin(request, email) {
  const response = await request.post(`${API}/auth/login`, { data: { email, password: PASSWORD } });
  expect(response.ok()).toBeTruthy();
  return { token: response.headers()['x-auth-token'], user: await response.json() };
}

async function loginWithToken(page, request, email) {
  const session = await apiLogin(request, email);
  await page.addInitScript(({ token, user }) => {
    window.localStorage.setItem('studynet-auth-token', token);
    window.localStorage.setItem('studynet-auth-user', JSON.stringify(user));
  }, session);
  return session;
}

async function groupIdByName(request, token, name) {
  const response = await request.get(`${API}/groups?keyword=${encodeURIComponent(name)}&size=50`, {
    headers: { 'X-Auth-Token': token },
  });
  const page = await response.json();
  const group = page.items.find((item) => item.name === name);
  expect(group, `không tìm thấy nhóm ${name}`).toBeTruthy();
  return group.id;
}

const panel = (page) => page.getByRole('dialog', { name: 'Trợ lý học tập' });

async function ask(page, question) {
  const input = page.getByLabel('Câu hỏi cho trợ lý');
  await input.fill(question);
  await input.press('Enter');
  await expect(panel(page).getByText(question).last()).toBeVisible();
}

test('UC-A: thành viên đăng nhập, hỏi trợ lý trong nhóm Big Data và mở trích dẫn tới tài liệu', async ({ page, request }) => {
  // đăng nhập qua form thật
  await page.goto('/login');
  await page.getByPlaceholder('your@email.com').fill('long@studynet.com');
  await page.getByPlaceholder('••••••••').fill(PASSWORD);
  await page.locator('button[type="submit"]').click();
  await expect(page).toHaveURL(/\/feed/);

  const { token } = await apiLogin(request, 'long@studynet.com');
  const groupId = await groupIdByName(request, token, BIG_DATA);
  await page.goto(`/groups/${groupId}`);
  await page.getByRole('button', { name: 'Hỏi trợ lý học tập' }).click();

  await expect(panel(page)).toBeVisible();
  await expect(panel(page)).toContainText(`Chỉ dùng tài liệu trong: ${BIG_DATA}`);
  await page.getByRole('button', { name: 'Cuộc trò chuyện mới' }).click();
  await expect(panel(page).getByText('Xin chào 👋')).toBeVisible();
  await page.screenshot({ path: `${SHOTS}/01-panel-empty.png` });

  await ask(page, 'Theo slide HDFS thì file được chia thành chunk kích thước bao nhiêu?');
  const citation = panel(page).getByRole('button', { name: /3\.3_HDFS\.pdf/ }).first();
  await expect(citation).toBeVisible({ timeout: 60_000 });
  await expect(panel(page)).toContainText('64');
  await expect(panel(page).getByText('Nguồn tham khảo')).toBeVisible();
  await page.screenshot({ path: `${SHOTS}/02-group-answer-with-citation.png` });

  // bấm chip [1] trong câu trả lời → highlight thẻ nguồn
  await panel(page).getByRole('button', { name: '1', exact: true }).first().click();
  // bấm thẻ nguồn → mở đúng bài viết trong nhóm và highlight
  await citation.click();
  const highlighted = page.locator('article.ring-4');
  await expect(highlighted).toHaveCount(1);
  await expect(highlighted).toContainText('3.3_HDFS.pdf');
  await page.screenshot({ path: `${SHOTS}/03-citation-opens-post.png` });
});

test('Phân quyền: người ngoài nhóm không thấy bài viết và không có nút trợ lý', async ({ page, request }) => {
  const { token } = await loginWithToken(page, request, 'an@studynet.com');
  const groupId = await groupIdByName(request, token, BIG_DATA);
  await page.goto(`/groups/${groupId}`);

  await expect(page.getByText('Nội dung dành cho thành viên')).toBeVisible();
  await expect(page.getByRole('button', { name: 'Hỏi trợ lý học tập' })).toHaveCount(0);
  await expect(page.locator('article')).toHaveCount(0);
  await expect(page.getByText('3.3_HDFS.pdf')).toHaveCount(0);
  await page.screenshot({ path: `${SHOTS}/04-non-member-locked.png` });
});

test('UC-B: hỏi từ Feed không lộ tài liệu nhóm khác, gợi ý đăng câu hỏi lên nhóm', async ({ page, request }) => {
  const { token } = await loginWithToken(page, request, 'an@studynet.com');
  const seGroupId = await groupIdByName(request, token, SOFTWARE_ENGINEERING);
  await page.goto('/feed');
  await page.getByRole('button', { name: 'Mở trợ lý học tập' }).click();
  await expect(panel(page)).toContainText('Tất cả nhóm bạn đã tham gia');
  await page.getByRole('button', { name: 'Cuộc trò chuyện mới' }).click();

  const question = 'Datanode gửi heartbeat cho Namenode bao lâu một lần?';
  await ask(page, question);
  await expect(panel(page).getByText('Chưa tìm thấy trong tài liệu')).toBeVisible({ timeout: 60_000 });
  await expect(panel(page)).not.toContainText('3.3_HDFS.pdf');
  await expect(panel(page)).not.toContainText(BIG_DATA);
  await page.screenshot({ path: `${SHOTS}/05-feed-no-answer.png` });

  await panel(page).locator('select').selectOption(String(seGroupId));
  await panel(page).getByRole('button', { name: 'Đăng câu hỏi' }).click();
  await expect(page).toHaveURL(new RegExp(`/groups/${seGroupId}`));
  await expect(page.getByPlaceholder('Viết nội dung bạn muốn chia sẻ với nhóm...')).toHaveValue(question);
  await expect(page.getByRole('button', { name: 'Câu hỏi', exact: true })).toHaveClass(/bg-indigo-600/);
  await page.screenshot({ path: `${SHOTS}/06-prefilled-question.png` });
});

test('UC-B: trả lời từ nhiều nhóm hiển thị tên nhóm trong trích dẫn; lịch sử phiên được lưu', async ({ page, request }) => {
  await loginWithToken(page, request, 'an@studynet.com');
  await page.goto('/feed');
  await page.getByRole('button', { name: 'Mở trợ lý học tập' }).click();
  await page.getByRole('button', { name: 'Cuộc trò chuyện mới' }).click();

  await ask(page, 'Perceptron là gì?');
  const citation = panel(page).getByRole('button', { name: /L10-neural-network\.pdf/ }).first();
  await expect(citation).toBeVisible({ timeout: 60_000 });
  await expect(citation).toContainText('Machine Learning - Nhập môn Học máy');
  await page.screenshot({ path: `${SHOTS}/07-feed-answer-multi-group.png` });

  await page.getByRole('button', { name: 'Lịch sử trò chuyện' }).click();
  await expect(panel(page).getByText('Perceptron là gì?').first()).toBeVisible();
  await page.screenshot({ path: `${SHOTS}/08-session-history.png` });
});

test('Responsive: panel toàn màn hình trên điện thoại', async ({ page, request }) => {
  await page.setViewportSize({ width: 390, height: 844 });
  await loginWithToken(page, request, 'an@studynet.com');
  await page.goto('/feed');
  await page.getByRole('button', { name: 'Mở trợ lý học tập' }).click();
  const box = await panel(page).boundingBox();
  expect(Math.round(box.width)).toBe(390);
  await page.screenshot({ path: `${SHOTS}/09-mobile-panel.png` });
  await page.keyboard.press('Escape');
  await expect(panel(page)).toHaveCount(0);
});
