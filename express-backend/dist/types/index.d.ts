import { ObjectId } from 'mongodb';
/**
 * User document shape in MongoDB.
 * Mirrors the user documents created/read by the Flask backend.
 */
export interface IUser {
    _id: ObjectId | string;
    name: string;
    email: string;
    phone: string;
    password: string;
    role: number;
    status: 'Active' | 'Inactive' | 'Pending';
    business_name?: string;
    center?: string;
    business_doc?: string | null;
    business_selfi?: string | null;
    profile_pic?: string;
    created_by?: string | null;
    created_by_name?: string;
    created_at?: Date;
    intro_tour_status?: {
        analysis: number;
        history: number;
        historyView: number;
    };
    show_intro_tour?: boolean;
}
//# sourceMappingURL=index.d.ts.map