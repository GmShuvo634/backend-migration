import { Db, Collection, Document } from 'mongodb';
/**
 * Connect to MongoDB.
 * Mirrors Flask's `mongo_db.db` usage via pymongo.
 */
export declare function connectDatabase(): Promise<Db>;
/**
 * Get the MongoDB database instance.
 */
export declare function getDb(): Db;
/**
 * Convenience helper — get a typed collection.
 */
export declare function getCollection<T extends Document = Document>(name: string): Collection<T>;
/**
 * Graceful shutdown.
 */
export declare function closeDatabase(): Promise<void>;
//# sourceMappingURL=database.d.ts.map