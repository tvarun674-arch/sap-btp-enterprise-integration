create table if not exists cases(id integer primary key,
message_id integer not null check(message_id>=0),
customer integer not null check(customer>=0),
amount integer not null check(amount>=0),
http_code integer not null check(http_code>=0),
attempt integer not null check(attempt>=0));
create table if not exists changes(stamp text, case_id int, action text, payload text);
create trigger if not exists log_insert after insert on cases
begin
  insert into changes values(datetime('now'),new.id,'insert',json_array(new.message_id,new.customer,new.amount,new.http_code,new.attempt));
end;
create trigger if not exists log_update after update on cases
begin
  insert into changes values(datetime('now'),new.id,'update',json_array(new.message_id,new.customer,new.amount,new.http_code,new.attempt));
end;
create view if not exists report as
with queue as (select *,row_number() over(partition by message_id order by id) seq from cases),
routing as (select *,case when seq>1 then 'Duplicate' when customer=0 or amount=0 then 'Invalid' when http_code between 200 and 299 then 'Delivered' when (http_code>=500 or http_code in (429,408)) and attempt<5 then 'Retry' else 'Dead letter' end status from queue)
select *,case when status='Retry' then 30*(1 << max(0,attempt-1)) end delay_seconds,
json_object('id',message_id,'buyer',customer,'value',amount) payload from routing;
