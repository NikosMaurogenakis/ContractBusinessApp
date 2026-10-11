window.FastSignLocales = window.FastSignLocales || {};

window.FastSignLocales.zh = {
    pageTitle: '安全文档签署 | FastSign.',
    successPageTitle: '文档签署成功 | FastSign.',

    secureEncryption: '安全加密',
    protectedDocument: '受保护的文档',
    verifyDescription: '请输入您的电子邮箱地址，以验证身份并访问此协议。',
    verifyEmailPlaceholder: '输入您的电子邮箱',
    verifyButton: '验证并访问文档',

    loadingDocument: '正在加载文档...',
    sentBy: '此文档由以下发件人通过安全方式发送给您',

    yourInformation: '您的信息',
    informationDescription: '请提供您的信息，以安全地签署此文档。',
    fullName: '姓名 *',
    fullNamePlaceholder: '例如：张伟',
    emailAddress: '电子邮箱地址 *',
    emailPlaceholder: 'wei@example.com',

    signBelow: '在下方签名',
    clear: '清除',
    drawSignature: '绘制您的签名',

    legalAgreement: '我在此具有法律约束力地同意，我在此文档上的电子签名根据 eIDAS 及全球电子签名法规，与手写签名具有同等效力。请阅读我们的 <a href="terms.html" class="underline hover:text-black">服务条款</a> 和 <a href="privacy.html" class="underline hover:text-black">隐私政策。</a>',

    signButton: '同意并签署文档',
    signAndPayButton: '签署并付款',
    adaptivePricingNotice: '通过 Stripe 使用当地货币付款时，汇率可能包含额外的货币转换费用。付款前请确认最终金额。如有此选项，您可以选择使用原始货币付款。您的银行也可能收取费用。',
    paymentRequiredAfterSigning: '签署后需要付款',
    signatureCompletePaymentPending: '签署已完成',
    paymentStillRequired: '您的签署已完成。所要求的付款仍待完成。',
    paymentCancelled: '付款已取消。您的签署已保存，所要求的付款仍待完成。',
    continueToPayment: '继续付款',
    startingPayment: '正在打开安全付款页面...',
    paymentStartFailed: '您的签署已保存，但无法打开付款页面。请重试。',
    protectedBy: '受 256 位 SSL 加密和审计日志保护',
    poweredBy: '安全电子签名由 <a href="index.html" class="font-bold text-gray-500 hover:text-black transition">FastSign.</a> 提供',

    unavailableCancelledTitle: '此协议已被取消',
    unavailableCancelledMessage: '发件人已取消此协议。您无需采取进一步操作。',
    unavailableDeclinedTitle: '此协议已被拒绝',
    unavailableExpiredTitle: '此协议已过期',
    unavailableSigningMessage: '此协议已无法继续签署。',
    linkUnavailable: '链接不可用',
    linkUnavailableMessage: '此协议已无法访问。',

    nameHint: '仅限字母（任何语言）— 允许空格、连字符和撇号。',

    declining: '正在拒绝...',
    failedDecline: '无法拒绝此协议。',
    agreementDeclinedTitle: '协议已拒绝',
    agreementDeclinedMessage: '您已拒绝此协议。发件人已收到通知。',

    documentSigned: '文档已签署！',
    allSignersCompleted: '所有签署人均已完成此协议。副本已发送至您的电子邮箱。',
    downloadSignedDocument: '下载已签署文档',
    alreadySigned: '您已签署此文档',
    waitingOtherSigners: '我们正在等待其他签署人完成此协议。所有人签署完成后，您将通过电子邮件收到一份副本。',

    checkboxRequired: '请勾选此复选框以继续。',

    invalidFullName: '请输入有效的姓名',
    invalidEmail: '请输入有效的电子邮箱地址',
    completeRequiredFields: '请填写所有必填的收件人字段',
    drawSignatureError: '请绘制您的签名',
    agreeLegalTerms: '请同意法律条款',

    validationPrefix: '',
    validationSeparator: '，',
    validationSuffix: '。',

    signingDocument: '正在签署文档...',
    signatureRecorded: '您的签名已记录！',
    failedToSign: '文档签署失败。',
    networkError: '网络错误。请重试。',

    secureDocument: '安全文档',
    secureSender: '安全发件人',

    otherActions: '其他操作',
    declineToSign: '拒绝签署',
    declineTitle: '拒绝签署？',
    declineDescription: '如果您拒绝，将无法再签署此协议。此操作将终止该协议，并通知发件人。',
    declineReasonLabel: '拒绝原因',
    optional: '可选',
    declinePlaceholder: '请告诉发件人您拒绝此协议的原因...',
    goBack: '返回',
    declineAgreement: '拒绝协议',

    successTitle: '文档已签署！',
    successMessagePrefix: '您的签名已安全记录，并具有法律约束力地关联至 ',
    successMessageSuffix: '。副本已自动发送给发件人。',
    yourDocument: '您的文档',
    downloadSignedPdf: '下载已签署的 PDF 副本',
    safeClose: '您现在可以安全地关闭此浏览器标签页。',

    documentNotFound: '找不到此文档。',
    invalidSigningSession: '您的签署会话无效或已过期。',
    signerNotFound: '找不到签署人信息。',

    cannotDeclineSigned: '已签署的协议无法再被拒绝。',
    declineDisabled: '发件人已禁用此协议的拒绝功能。',
    declineReasonTooLong: '拒绝原因不得超过 500 个字符。',
    cannotDeclineAfterSigning: '签署后无法拒绝此协议。',
    declineAssignedOnly: '只有指定的收件人才能拒绝此协议。',

    fieldRequired: '此字段为必填项。',
    fieldTooLong: '此值过长。',
    fieldInvalidNumber: '请输入有效的数字。',
    fieldInvalidDate: '请输入有效的日期。',
    fieldInvalidValue: '请输入有效的值.',

    languageSelector: '语言',
    documentPreview: '文档预览',
    verifyEmailAria: '用于验证的电子邮箱地址',
    signaturePad: '签名绘制区域',
    companyLogo: '公司徽标',
};