import { ObjectId } from 'mongodb';
import { getDb } from '../config/database';
import {
  ROLE_ADMIN,
  ROLE_CLIENT,
  ADMIN_EMAIL,
  ADMIN_PLAIN_PASSWORD,
  ADMIN_PHONE,
} from '../config';
import { checkPassword, hashPassword } from '../utils/password';
import { generateOtp, sendOtp } from '../utils/otp';
import { uploadWithFallback } from '../utils/upload';
import { BadRequestError, UnauthorizedError, ForbiddenError, NotFoundError } from '../utils/errors';
import { IUser } from '../types';

export const login = async (email: string, password: string): Promise<any> => {
  if (email === ADMIN_EMAIL && password === ADMIN_PLAIN_PASSWORD) {
    return {
      user_id: 'admin',
      role: ROLE_ADMIN,
    };
  }

  const usersCollection = getDb().collection<IUser>('users');
  const user = await usersCollection.findOne({ email });

  if (user && (await checkPassword(password, user.password))) {
    if ((user.status || 'Inactive') !== 'Active') {
      throw new ForbiddenError('Your account is inactive. Please contact the administrator.');
    }

    return {
      user_id: String(user._id),
      role: user.role,
    };
  }

  throw new UnauthorizedError('Invalid credentials, please try again.');
};

export const sendOtpService = async (phone: string, dialCode = '91'): Promise<{ otp: string; expiry: number }> => {
  const otp = generateOtp();
  const expiry = Math.floor(Date.now() / 1000) + 5 * 60; // 5 minutes

  const sent = await sendOtp(phone, dialCode, otp);
  if (!sent) {
    throw new Error('Failed to send OTP via API');
  }

  return { otp, expiry };
};

export const signupSendOtpService = async (
  name: string,
  businessName: string,
  phone: string,
  email: string,
  center: string,
  dialCode = '880'
): Promise<{ otp: string; expiry: number }> => {
  const usersCollection = getDb().collection<IUser>('users');

  if (await usersCollection.findOne({ email })) {
    throw new BadRequestError('Email already in use');
  }
  if (await usersCollection.findOne({ phone })) {
    throw new BadRequestError('Phone number already in use');
  }

  return sendOtpService(phone, dialCode);
};

export const signupService = async (
  name: string,
  business_name: string,
  email: string,
  phone: string,
  center: string,
  files: { [fieldname: string]: Express.Multer.File[] } | undefined
): Promise<void> => {
  const usersCollection = getDb().collection<IUser>('users');

  if (await usersCollection.findOne({ email })) {
    throw new BadRequestError('Email already in use');
  }
  if (await usersCollection.findOne({ phone })) {
    throw new BadRequestError('Phone number already in use');
  }

  let businessDocUrl: string | null = null;
  const businessDocFile = files?.business_doc?.[0];
  if (businessDocFile && businessDocFile.originalname) {
    businessDocUrl = await uploadWithFallback(businessDocFile, 'IVAC-BD/business_docs', 'business_docs', 'auto');
  }

  let businessSelfiUrl: string | null = null;
  const businessSelfiFile = files?.business_selfi?.[0];
  if (businessSelfiFile && businessSelfiFile.originalname) {
    businessSelfiUrl = await uploadWithFallback(businessSelfiFile, 'IVAC-BD/business_selfis', 'business_selfis', 'image');
  }

  const randomPassword = String(Math.floor(10000000 + Math.random() * 90000000));
  const hashedPassword = await hashPassword(randomPassword);

  const userData: Omit<IUser, '_id'> = {
    name,
    business_name,
    email,
    phone,
    center,
    password: hashedPassword,
    role: ROLE_CLIENT,
    status: 'Pending',
    business_doc: businessDocUrl,
    business_selfi: businessSelfiUrl,
    created_by: null,
    created_by_name: 'Self Signup',
    created_at: new Date(),
    intro_tour_status: { analysis: 0, history: 0, historyView: 0 },
  };

  const result = await usersCollection.insertOne(userData as any);

  if (!result.insertedId) {
    throw new Error('Signup failed during database insertion.');
  }
};

export const verifyOtpService = async (phone: string): Promise<any> => {
  const usersCollection = getDb().collection<IUser>('users');

  if (phone === ADMIN_PHONE) {
    const user = await usersCollection.findOne({ phone });
    if (!user) {
      return { user_id: 'admin', role: ROLE_ADMIN };
    }
  }

  let user = await usersCollection.findOne({ phone });
  if (!user) {
    user = await usersCollection.findOne({ phone: phone.replace(/^0+/, '') });
  }

  if (user) {
    if ((user.status || 'Inactive') !== 'Active') {
      if (user.created_by_name === 'Self Signup' && !user.created_by) {
        throw new ForbiddenError('Your account is under review. Please wait for admin approval to login.');
      }
      throw new ForbiddenError('Your account is inactive. Please contact support.');
    }
    return { user_id: String(user._id), role: user.role };
  }

  throw new NotFoundError('User not found with this phone number.');
};
