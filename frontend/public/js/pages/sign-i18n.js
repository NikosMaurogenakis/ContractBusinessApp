const SIGN_LANGUAGES = ['en', 'de', 'el'];

const SIGN_TRANSLATIONS = {
    en: {
        pageTitle: 'Secure Document Signing | FastSign.',
        secureEncryption: 'Secure Encryption',
        protectedDocument: 'Protected Document',
        verifyDescription: 'Please enter your email address to verify identity and unlock this agreement.',
        verifyEmailPlaceholder: 'Enter your email',
        verifyButton: 'Verify & Access Document',
        loadingDocument: 'Loading document...',
        sentBy: 'This document was sent to you securely by',
        yourInformation: 'Your Information',
        informationDescription: 'Please provide your details to securely sign this open document.',
        fullName: 'Full Name *',
        fullNamePlaceholder: 'e.g. John Doe',
        emailAddress: 'Email Address *',
        signBelow: 'Sign Below',
        clear: 'Clear',
        drawSignature: 'Draw your signature',
        legalAgreement: 'I legally agree that my electronic signature on this document is as valid as a handwritten signature pursuant to eIDAS and global e-signature regulations. Read our <a href="terms.html" class="underline hover:text-black">Terms of Service</a> & <a href="privacy.html" class="underline hover:text-black">Privacy Policy.</a>',
        signButton: 'Agree & Sign Document',
        protectedBy: 'Protected by 256-bit SSL encryption & audit logging',
        poweredBy: 'Secure electronic signatures powered by <a href="index.html" class="font-bold text-gray-500 hover:text-black transition">FastSign.</a>',
        unavailableCancelledTitle: 'This agreement has been cancelled',
        unavailableCancelledMessage: 'The sender has cancelled this agreement. No further action is required.',
        unavailableDeclinedTitle: 'This agreement has been declined',
        unavailableExpiredTitle: 'This agreement has expired',
        unavailableSigningMessage: 'This agreement is no longer available for signing.',
        linkUnavailable: 'Link Unavailable',
        linkUnavailableMessage: 'This agreement is no longer accessible.',
        nameHint: 'Letters only (any language) — spaces, hyphens and apostrophes allowed.',
        declining: 'Declining...',
        failedDecline: 'Failed to decline agreement.',
        agreementDeclinedTitle: 'Agreement Declined',
        agreementDeclinedMessage: 'You declined this agreement. The sender has been notified.',
        documentSigned: 'Document Signed!',
        allSignersCompleted: 'All signers have completed this agreement. A copy has been sent to your email.',
        downloadSignedDocument: 'Download Signed Document',
        alreadySigned: "You've already signed",
        waitingOtherSigners: "We're waiting for the other signer(s) to complete this agreement. You'll receive a copy by email once everyone has signed.",
        checkboxRequired: 'Please check this box to continue.',
        invalidFullName: 'enter a valid full name',
        invalidEmail: 'enter a valid email address',
        completeRequiredFields: 'complete all required recipient fields',
        drawSignatureError: 'draw your signature',
        agreeLegalTerms: 'agree to the legal terms',
        validationPrefix: 'Please ',
        validationSeparator: ', ',
        validationSuffix: '.',
        signingDocument: 'Signing Document...',
        signatureRecorded: 'Your signature was recorded!',
        failedToSign: 'Failed to sign document.',
        networkError: 'Network error. Please try again.',
        secureDocument: 'Secure Document',
        secureSender: 'Secure Sender',
        otherActions: 'Other actions',
        declineToSign: 'Decline to sign',
        declineTitle: 'Decline to sign?',
        declineDescription: 'By declining, you will no longer be able to sign this agreement. This action will end the agreement. The sender will be notified.',
        declineReasonLabel: 'Reason for declining',
        optional: 'optional',
        declinePlaceholder: 'Tell the sender why you are declining this agreement...',
        goBack: 'Go Back',
        declineAgreement: 'Decline Agreement',
        successPageTitle: 'Document Signed Successfully | FastSign.',
        successTitle: 'Document Signed!',
        successMessagePrefix: 'Your signature has been securely recorded and legally bound to ',
        successMessageSuffix: '. A copy has been automatically sent to the sender.',
        yourDocument: 'your document',
        downloadSignedPdf: 'Download Signed PDF Copy',
        safeClose: 'You can safely close this browser tab now.'
    },

    de: {
        pageTitle: 'Sichere Dokumentenunterzeichnung | FastSign.',
        secureEncryption: 'Sichere Verschlüsselung',
        protectedDocument: 'Geschütztes Dokument',
        verifyDescription: 'Bitte geben Sie Ihre E-Mail-Adresse ein, um Ihre Identität zu bestätigen und auf diese Vereinbarung zuzugreifen.',
        verifyEmailPlaceholder: 'E-Mail-Adresse eingeben',
        verifyButton: 'Bestätigen & Dokument öffnen',
        loadingDocument: 'Dokument wird geladen...',
        sentBy: 'Dieses Dokument wurde Ihnen sicher gesendet von',
        yourInformation: 'Ihre Angaben',
        informationDescription: 'Bitte geben Sie Ihre Daten ein, um dieses Dokument sicher zu unterzeichnen.',
        fullName: 'Vollständiger Name *',
        fullNamePlaceholder: 'z. B. Max Mustermann',
        emailAddress: 'E-Mail-Adresse *',
        signBelow: 'Hier unterschreiben',
        clear: 'Löschen',
        drawSignature: 'Unterschrift zeichnen',
        legalAgreement: 'Ich bestätige rechtsverbindlich, dass meine elektronische Unterschrift auf diesem Dokument gemäß eIDAS und den geltenden Vorschriften für elektronische Signaturen einer handschriftlichen Unterschrift gleichgestellt ist. Lesen Sie unsere <a href="terms.html" class="underline hover:text-black">Nutzungsbedingungen</a> und <a href="privacy.html" class="underline hover:text-black">Datenschutzerklärung.</a>',
        signButton: 'Zustimmen & Dokument unterschreiben',
        protectedBy: 'Geschützt durch 256-Bit-SSL-Verschlüsselung und Audit-Protokollierung',
        poweredBy: 'Sichere elektronische Signaturen mit <a href="index.html" class="font-bold text-gray-500 hover:text-black transition">FastSign.</a>',
        unavailableCancelledTitle: 'Diese Vereinbarung wurde storniert',
        unavailableCancelledMessage: 'Der Absender hat diese Vereinbarung storniert. Es ist keine weitere Aktion erforderlich.',
        unavailableDeclinedTitle: 'Diese Vereinbarung wurde abgelehnt',
        unavailableExpiredTitle: 'Diese Vereinbarung ist abgelaufen',
        unavailableSigningMessage: 'Diese Vereinbarung steht nicht mehr zur Unterzeichnung zur Verfügung.',
        linkUnavailable: 'Link nicht verfügbar',
        linkUnavailableMessage: 'Diese Vereinbarung ist nicht mehr zugänglich.',
        nameHint: 'Nur Buchstaben – Leerzeichen, Bindestriche und Apostrophe sind erlaubt.',
        declining: 'Wird abgelehnt...',
        failedDecline: 'Die Vereinbarung konnte nicht abgelehnt werden.',
        agreementDeclinedTitle: 'Vereinbarung abgelehnt',
        agreementDeclinedMessage: 'Sie haben diese Vereinbarung abgelehnt. Der Absender wurde benachrichtigt.',
        documentSigned: 'Dokument unterzeichnet!',
        allSignersCompleted: 'Alle Unterzeichner haben diese Vereinbarung abgeschlossen. Eine Kopie wurde an Ihre E-Mail-Adresse gesendet.',
        downloadSignedDocument: 'Unterzeichnetes Dokument herunterladen',
        alreadySigned: 'Sie haben bereits unterschrieben',
        waitingOtherSigners: 'Wir warten darauf, dass die anderen Unterzeichner diese Vereinbarung abschließen. Sie erhalten eine Kopie per E-Mail, sobald alle unterschrieben haben.',
        checkboxRequired: 'Bitte aktivieren Sie dieses Kontrollkästchen, um fortzufahren.',
        invalidFullName: 'geben Sie einen gültigen vollständigen Namen ein',
        invalidEmail: 'geben Sie eine gültige E-Mail-Adresse ein',
        completeRequiredFields: 'füllen Sie alle Pflichtfelder aus',
        drawSignatureError: 'zeichnen Sie Ihre Unterschrift',
        agreeLegalTerms: 'stimmen Sie den rechtlichen Bedingungen zu',
        validationPrefix: 'Bitte ',
        validationSeparator: ', ',
        validationSuffix: '.',
        signingDocument: 'Dokument wird unterzeichnet...',
        signatureRecorded: 'Ihre Unterschrift wurde gespeichert!',
        failedToSign: 'Das Dokument konnte nicht unterzeichnet werden.',
        networkError: 'Netzwerkfehler. Bitte versuchen Sie es erneut.',
        secureDocument: 'Sicheres Dokument',
        secureSender: 'Sicherer Absender',
        otherActions: 'Weitere Aktionen',
        declineToSign: 'Unterzeichnung ablehnen',
        declineTitle: 'Unterzeichnung ablehnen?',
        declineDescription: 'Wenn Sie ablehnen, können Sie diese Vereinbarung nicht mehr unterzeichnen. Die Vereinbarung wird beendet und der Absender wird benachrichtigt.',
        declineReasonLabel: 'Grund für die Ablehnung',
        optional: 'optional',
        declinePlaceholder: 'Teilen Sie dem Absender mit, warum Sie diese Vereinbarung ablehnen...',
        goBack: 'Zurück',
        declineAgreement: 'Vereinbarung ablehnen',
        successPageTitle: 'Dokument erfolgreich unterzeichnet | FastSign.',
        successTitle: 'Dokument unterzeichnet!',
        successMessagePrefix: 'Ihre Unterschrift wurde sicher erfasst und rechtsverbindlich mit ',
        successMessageSuffix: ' verknüpft. Eine Kopie wurde automatisch an den Absender gesendet.',
        yourDocument: 'Ihrem Dokument',
        downloadSignedPdf: 'Unterzeichnete PDF herunterladen',
        safeClose: 'Sie können diesen Browser-Tab jetzt sicher schließen.'
    },

    el: {
        pageTitle: 'Ασφαλής Υπογραφή Εγγράφου | FastSign.',
        secureEncryption: 'Ασφαλής Κρυπτογράφηση',
        protectedDocument: 'Προστατευμένο Έγγραφο',
        verifyDescription: 'Εισαγάγετε τη διεύθυνση email σας για να επιβεβαιώσετε την ταυτότητά σας και να αποκτήσετε πρόσβαση στη συμφωνία.',
        verifyEmailPlaceholder: 'Εισαγάγετε το email σας',
        verifyButton: 'Επιβεβαίωση & Πρόσβαση στο Έγγραφο',
        loadingDocument: 'Φόρτωση εγγράφου...',
        sentBy: 'Αυτό το έγγραφο σας στάλθηκε με ασφάλεια από',
        yourInformation: 'Τα Στοιχεία σας',
        informationDescription: 'Συμπληρώστε τα στοιχεία σας για να υπογράψετε με ασφάλεια αυτό το έγγραφο.',
        fullName: 'Ονοματεπώνυμο *',
        fullNamePlaceholder: 'π.χ. Γιώργος Παπαδόπουλος',
        emailAddress: 'Διεύθυνση Email *',
        signBelow: 'Υπογράψτε Παρακάτω',
        clear: 'Καθαρισμός',
        drawSignature: 'Σχεδιάστε την υπογραφή σας',
        legalAgreement: 'Συμφωνώ ότι η ηλεκτρονική υπογραφή μου σε αυτό το έγγραφο έχει την ίδια ισχύ με χειρόγραφη υπογραφή σύμφωνα με τον eIDAS και τους ισχύοντες κανονισμούς ηλεκτρονικών υπογραφών. Διαβάστε τους <a href="terms.html" class="underline hover:text-black">Όρους Χρήσης</a> και την <a href="privacy.html" class="underline hover:text-black">Πολιτική Απορρήτου.</a>',
        signButton: 'Συμφωνώ & Υπογράφω',
        protectedBy: 'Προστασία με κρυπτογράφηση SSL 256-bit και καταγραφή ενεργειών',
        poweredBy: 'Ασφαλείς ηλεκτρονικές υπογραφές μέσω <a href="index.html" class="font-bold text-gray-500 hover:text-black transition">FastSign.</a>',
        unavailableCancelledTitle: 'Η συμφωνία ακυρώθηκε',
        unavailableCancelledMessage: 'Ο αποστολέας ακύρωσε αυτή τη συμφωνία. Δεν απαιτείται κάποια άλλη ενέργεια.',
        unavailableDeclinedTitle: 'Η συμφωνία απορρίφθηκε',
        unavailableExpiredTitle: 'Η συμφωνία έχει λήξει',
        unavailableSigningMessage: 'Αυτή η συμφωνία δεν είναι πλέον διαθέσιμη για υπογραφή.',
        linkUnavailable: 'Ο σύνδεσμος δεν είναι διαθέσιμος',
        linkUnavailableMessage: 'Αυτή η συμφωνία δεν είναι πλέον προσβάσιμη.',
        nameHint: 'Επιτρέπονται γράμματα οποιασδήποτε γλώσσας, κενά, παύλες και απόστροφοι.',
        declining: 'Απόρριψη...',
        failedDecline: 'Δεν ήταν δυνατή η απόρριψη της συμφωνίας.',
        agreementDeclinedTitle: 'Η Συμφωνία Απορρίφθηκε',
        agreementDeclinedMessage: 'Απορρίψατε αυτή τη συμφωνία. Ο αποστολέας ενημερώθηκε.',
        documentSigned: 'Το Έγγραφο Υπογράφηκε!',
        allSignersCompleted: 'Όλοι οι υπογράφοντες ολοκλήρωσαν αυτή τη συμφωνία. Ένα αντίγραφο στάλθηκε στο email σας.',
        downloadSignedDocument: 'Λήψη Υπογεγραμμένου Εγγράφου',
        alreadySigned: 'Έχετε ήδη υπογράψει',
        waitingOtherSigners: 'Περιμένουμε τους υπόλοιπους υπογράφοντες να ολοκληρώσουν τη συμφωνία. Θα λάβετε αντίγραφο μέσω email όταν υπογράψουν όλοι.',
        checkboxRequired: 'Επιλέξτε αυτό το πλαίσιο για να συνεχίσετε.',
        invalidFullName: 'εισαγάγετε ένα έγκυρο ονοματεπώνυμο',
        invalidEmail: 'εισαγάγετε μια έγκυρη διεύθυνση email',
        completeRequiredFields: 'συμπληρώστε όλα τα υποχρεωτικά πεδία',
        drawSignatureError: 'σχεδιάστε την υπογραφή σας',
        agreeLegalTerms: 'αποδεχτείτε τους νομικούς όρους',
        validationPrefix: 'Παρακαλώ ',
        validationSeparator: ', ',
        validationSuffix: '.',
        signingDocument: 'Υπογραφή εγγράφου...',
        signatureRecorded: 'Η υπογραφή σας καταχωρήθηκε!',
        failedToSign: 'Δεν ήταν δυνατή η υπογραφή του εγγράφου.',
        networkError: 'Σφάλμα δικτύου. Δοκιμάστε ξανά.',
        secureDocument: 'Ασφαλές Έγγραφο',
        secureSender: 'Ασφαλής Αποστολέας',
        otherActions: 'Περισσότερες ενέργειες',
        declineToSign: 'Απόρριψη υπογραφής',
        declineTitle: 'Απόρριψη υπογραφής;',
        declineDescription: 'Αν απορρίψετε τη συμφωνία, δεν θα μπορείτε πλέον να την υπογράψετε. Η συμφωνία θα τερματιστεί και ο αποστολέας θα ενημερωθεί.',
        declineReasonLabel: 'Λόγος απόρριψης',
        optional: 'προαιρετικό',
        declinePlaceholder: 'Πείτε στον αποστολέα γιατί απορρίπτετε αυτή τη συμφωνία...',
        goBack: 'Επιστροφή',
        declineAgreement: 'Απόρριψη Συμφωνίας',
        successPageTitle: 'Το Έγγραφο Υπογράφηκε Επιτυχώς | FastSign.',
        successTitle: 'Το Έγγραφο Υπογράφηκε!',
        successMessagePrefix: 'Η υπογραφή σας καταχωρήθηκε με ασφάλεια και συνδέθηκε νομικά με ',
        successMessageSuffix: '. Ένα αντίγραφο στάλθηκε αυτόματα στον αποστολέα.',
        yourDocument: 'το έγγραφό σας',
        downloadSignedPdf: 'Λήψη Υπογεγραμμένου PDF',
        safeClose: 'Μπορείτε τώρα να κλείσετε με ασφάλεια αυτή την καρτέλα.'
    }
};

function getInitialSignerLanguage() {
    const saved = localStorage.getItem('fastsign_signer_language');
    if (saved && SIGN_LANGUAGES.includes(saved)) return saved;

    const browserLanguage = (navigator.language || 'en')
        .split('-')[0]
        .toLowerCase();

    return SIGN_LANGUAGES.includes(browserLanguage)
        ? browserLanguage
        : 'en';
}

function applySignerLanguage(language) {
    const lang = SIGN_LANGUAGES.includes(language)
        ? language
        : 'en';

    const translations = SIGN_TRANSLATIONS[lang];

    document.documentElement.lang = lang;
    const pageTitleKey =
        document.documentElement.dataset.i18nTitleKey || 'pageTitle';

    if (translations[pageTitleKey]) {
        document.title = translations[pageTitleKey];
    }

    document.querySelectorAll('[data-i18n]').forEach(element => {
        const key = element.dataset.i18n;
        if (translations[key] !== undefined) {
            element.textContent = translations[key];
        }
    });

    document.querySelectorAll('[data-i18n-html]').forEach(element => {
        const key = element.dataset.i18nHtml;
        if (translations[key] !== undefined) {
            element.innerHTML = translations[key];
        }
    });

    document.querySelectorAll('[data-i18n-placeholder]').forEach(element => {
        const key = element.dataset.i18nPlaceholder;
        if (translations[key] !== undefined) {
            element.placeholder = translations[key];
        }
    });

    document.querySelectorAll('[data-i18n-title]').forEach(element => {
        const key = element.dataset.i18nTitle;
        if (translations[key] !== undefined) {
            element.title = translations[key];
        }
    });

    const selector = document.getElementById('sign-language-select');
    if (selector) selector.value = lang;

    document.documentElement.classList.remove('i18n-pending');
}

function setSignerLanguage(language) {
    if (!SIGN_LANGUAGES.includes(language)) return;

    localStorage.setItem(
        'fastsign_signer_language',
        language
    );

    applySignerLanguage(language);
}

function signT(key) {
    const lang = document.documentElement.lang || 'en';

    return SIGN_TRANSLATIONS[lang]?.[key]
        ?? SIGN_TRANSLATIONS.en[key]
        ?? key;
}

window.FastSignI18n = {
    t: signT,
    setLanguage: setSignerLanguage,
    getLanguage: () => document.documentElement.lang || 'en'
};

document.addEventListener('DOMContentLoaded', () => {
    applySignerLanguage(getInitialSignerLanguage());

    document
        .getElementById('sign-language-select')
        ?.addEventListener('change', event => {
            setSignerLanguage(event.target.value);
        });
});