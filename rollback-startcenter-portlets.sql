-- Removes the UX portlets added to CROW's Start Center (SCCONFIGID 2). Run in db2 as db2inst1 after "connect to BLUDB".
delete from maximo.kpilconfig where layoutid in (select layoutid from maximo.layout where scconfigid=2 and description like 'UX %');
delete from maximo.kpigconfig where layoutid in (select layoutid from maximo.layout where scconfigid=2 and description like 'UX %');
delete from maximo.layout where scconfigid=2 and description like 'UX %';
commit;
