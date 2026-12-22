/** Gửi link onboarding qua email: đúng đường dẫn BE (gạch dưới) và coi `success:false` (BE trả 200) là lỗi. */
import { beforeEach, describe, expect, it, vi } from 'vitest';

const post = vi.hoisted(() => vi.fn());
vi.mock('../utils/api', () => ({ managementApi: { post, get: vi.fn() } }));

import { onboardingService } from './onboarding.service';

describe('sendEmployeeEmail', () => {
  beforeEach(() => post.mockReset());

  it('gọi /send_employee_email/ (gạch ngang là 404)', async () => {
    post.mockResolvedValue({ data: { success: true, message: 'Đã gửi' } });
    await expect(onboardingService.sendEmployeeEmail(7)).resolves.toMatchObject({ success: true });
    expect(post).toHaveBeenCalledWith('/api-hrm/onboardings/7/send_employee_email/');
  });

  it('BE trả 200 kèm success:false → ném lỗi kèm lý do', async () => {
    post.mockResolvedValue({ data: { success: false, message: 'Không thể gửi email đến a@example.com.', error: 'Gmail API error' } });
    const err = await onboardingService.sendEmployeeEmail(7).catch((e) => e);
    expect(err).toBeInstanceOf(Error);
    expect(err.response.data.message).toBe('Không thể gửi email đến a@example.com.');
  });
});

describe('generateToken', () => {
  beforeEach(() => post.mockReset());

  it('mặc định không ép tạo link mới; force=true thì gửi {force:true}', async () => {
    post.mockResolvedValue({ data: { success: true, message: '', data: { token: 't', expires_at: '', employee_form_url: '' } } });
    await onboardingService.generateToken(3);
    expect(post).toHaveBeenLastCalledWith('/api-hrm/onboardings/3/generate_employee_token/', {});
    await onboardingService.generateToken(3, true);
    expect(post).toHaveBeenLastCalledWith('/api-hrm/onboardings/3/generate_employee_token/', { force: true });
  });
});
