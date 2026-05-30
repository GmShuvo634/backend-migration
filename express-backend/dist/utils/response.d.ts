import { Response } from 'express';
export interface ApiResponse<T = any> {
    success: boolean;
    data?: T;
    message?: string;
    error?: any;
}
export declare const sendSuccess: <T>(res: Response, data?: T, message?: string, statusCode?: number) => Response;
export declare const sendError: (res: Response, message: string, statusCode?: number, error?: any) => Response;
//# sourceMappingURL=response.d.ts.map