export declare const login: (email: string, password: string) => Promise<any>;
export declare const sendOtpService: (phone: string, dialCode?: string) => Promise<{
    otp: string;
    expiry: number;
}>;
export declare const signupSendOtpService: (name: string, businessName: string, phone: string, email: string, center: string, dialCode?: string) => Promise<{
    otp: string;
    expiry: number;
}>;
export declare const signupService: (name: string, business_name: string, email: string, phone: string, center: string, files: {
    [fieldname: string]: Express.Multer.File[];
} | undefined) => Promise<void>;
export declare const verifyOtpService: (phone: string) => Promise<any>;
//# sourceMappingURL=auth.service.d.ts.map