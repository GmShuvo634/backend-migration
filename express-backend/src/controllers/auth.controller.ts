import { Request, Response } from 'express';
import { sendSuccess } from '../utils/response';
import { catchAsync } from '../middleware/async.middleware';
import { BadRequestError } from '../utils/errors';
import logger from '../utils/logger';
import {
  login,
  sendOtpService,
  signupSendOtpService,
  signupService,
  verifyOtpService,
} from '../services/auth.service';

export const loginGet = (req: Request, res: Response): void => {
  sendSuccess(res, null, 'Login page');
};

export const loginPost = catchAsync(async (req: Request, res: Response): Promise<void> => {
  const { email, password } = req.body;

  if (!email || !password) {
    throw new BadRequestError('Email and password are required');
  }

  const { user_id, role } = await login(email, password);

  req.session.logged_in = true;
  req.session.user_id = user_id;
  req.session.role = role;

  sendSuccess(res, { redirect: '/' }, 'Login successful');
});

export const sendOtpHandler = catchAsync(async (req: Request, res: Response): Promise<void> => {
  const { phone, dialCode = '91' } = req.body;

  if (!phone) {
    throw new BadRequestError('Phone number is required');
  }

  const { otp, expiry } = await sendOtpService(phone, dialCode);

  req.session.pending_otp = otp;
  req.session.pending_phone = phone;
  req.session.pending_dial_code = dialCode;
  req.session.otp_expiry = expiry;

  logger.info(`Sending OTP ${otp} to ${dialCode}${phone}`);
  sendSuccess(res, null, 'OTP sent successfully');
});

export const signupSendOtpHandler = catchAsync(async (req: Request, res: Response): Promise<void> => {
  const { name, businessName, phone, email, center, dialCode = '880' } = req.body;

  if (!name || !businessName || !phone || !email || !center) {
    throw new BadRequestError('All fields are required');
  }

  const { otp, expiry } = await signupSendOtpService(name, businessName, phone, email, center, dialCode);

  req.session.signup_otp = otp;
  req.session.signup_phone = phone;
  req.session.signup_email = email;
  req.session.signup_otp_expiry = expiry;

  logger.info(`Sending Signup OTP ${otp} to ${dialCode}${phone}`);
  sendSuccess(res, null, 'OTP sent successfully');
});

export const signupHandler = catchAsync(async (req: Request, res: Response): Promise<void> => {
  const { name, business_name, email, phone, center, otp } = req.body;

  if (!name || !business_name || !email || !phone || !center || !otp) {
    throw new BadRequestError('Please fill all required fields and enter OTP');
  }

  const storedOtp = req.session.signup_otp;
  const storedPhone = req.session.signup_phone;
  const expiry = req.session.signup_otp_expiry;

  if (!storedOtp || !storedPhone || !expiry) {
    throw new BadRequestError('Session expired. Please resend OTP.');
  }

  if (Math.floor(Date.now() / 1000) > expiry) {
    throw new BadRequestError('OTP expired.');
  }

  if (String(otp) !== String(storedOtp) || String(phone) !== String(storedPhone)) {
    throw new BadRequestError('Invalid OTP.');
  }

  const files = req.files as { [fieldname: string]: Express.Multer.File[] } | undefined;

  await signupService(name, business_name, email, phone, center, files);

  delete req.session.signup_otp;
  delete req.session.signup_otp_expiry;

  sendSuccess(
    res,
    { redirect: '/login' },
    'Signup successful! Your account is under review. Please wait for admin approval before you can login.'
  );
});

export const verifyOtpHandler = catchAsync(async (req: Request, res: Response): Promise<void> => {
  const { phone, otp } = req.body;

  if (!phone || !otp) {
    throw new BadRequestError('Phone and OTP are required');
  }

  const storedOtp = req.session.pending_otp;
  const storedPhone = req.session.pending_phone;
  const expiry = req.session.otp_expiry;

  if (!storedOtp || !storedPhone || !expiry) {
    throw new BadRequestError('Session expired. Please resend OTP.');
  }

  if (Math.floor(Date.now() / 1000) > expiry) {
    throw new BadRequestError('OTP expired.');
  }

  if (String(otp) !== String(storedOtp) || String(phone) !== String(storedPhone)) {
    throw new BadRequestError('Invalid OTP.');
  }

  delete req.session.pending_otp;
  delete req.session.otp_expiry;

  const { user_id, role } = await verifyOtpService(phone);

  req.session.logged_in = true;
  req.session.user_id = user_id;
  req.session.role = role;

  sendSuccess(res, { redirect: '/' }, 'OTP verified successfully');
});

export const logoutHandler = (req: Request, res: Response): void => {
  req.session.destroy((err) => {
    if (err) {
      logger.error(`Error destroying session: ${err.message}`);
    }
    res.redirect('/login');
  });
};
