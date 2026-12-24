-- Run on a fresh private werewolf database after installing the upstream schema.
-- Does not alter existing group or player language preferences.
USE [werewolf];
GO
IF NOT EXISTS (SELECT 1 FROM dbo.[Language] WHERE FileName = N'Iraqi')
    INSERT INTO dbo.[Language] ([Name],[Base],[Variant],[FileName],[IsDefault],[LangCode])
    VALUES (N'Iraqi',N'عراقي',N'لهجة عراقية',N'Iraqi',1,N'ar-IQ');
GO
