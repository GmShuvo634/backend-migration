import { v2 as cloudinary } from 'cloudinary';
import { config } from './index';
import logger from '../utils/logger';

/**
 * Configure Cloudinary SDK.
 * Mirrors Flask's cloudinary.config(...) block.
 */
cloudinary.config({
  cloud_name: config.cloudinary.cloudName,
  api_key: config.cloudinary.apiKey,
  api_secret: config.cloudinary.apiSecret,
  secure: true,
});

logger.info('Cloudinary configured');

export default cloudinary;
