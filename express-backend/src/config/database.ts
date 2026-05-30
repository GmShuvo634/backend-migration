import { MongoClient, Db, Collection, Document } from 'mongodb';
import { config } from './index';
import logger from '../utils/logger';

let client: MongoClient;
let db: Db;

/**
 * Connect to MongoDB.
 * Mirrors Flask's `mongo_db.db` usage via pymongo.
 */
export async function connectDatabase(): Promise<Db> {
  try {
    client = new MongoClient(config.mongodbUri);
    await client.connect();
    db = client.db(); // Uses the DB name from the connection URI
    logger.info('Connected to MongoDB successfully');
    return db;
  } catch (error) {
    logger.error('Failed to connect to MongoDB', { error });
    process.exit(1);
  }
}

/**
 * Get the MongoDB database instance.
 */
export function getDb(): Db {
  if (!db) {
    throw new Error('Database not initialised. Call connectDatabase() first.');
  }
  return db;
}

/**
 * Convenience helper — get a typed collection.
 */
export function getCollection<T extends Document = Document>(name: string): Collection<T> {
  return getDb().collection<T>(name);
}

/**
 * Graceful shutdown.
 */
export async function closeDatabase(): Promise<void> {
  if (client) {
    await client.close();
    logger.info('MongoDB connection closed');
  }
}
