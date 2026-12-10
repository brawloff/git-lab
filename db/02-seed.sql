INSERT INTO genres(id, name, description) VALUES
('10000000-0000-4000-8000-000000000001', 'Анимация', 'Анимационные короткометражные фильмы'),
('10000000-0000-4000-8000-000000000002', 'Фантастика', 'Фантастические и экспериментальные фильмы')
ON CONFLICT(id) DO NOTHING;

INSERT INTO movies(id,title,description,release_year,duration_minutes,genre_id,age_rating,media_url,status,paid) VALUES
('20000000-0000-4000-8000-000000000001','Big Buck Bunny','Открытый короткометражный фильм о кролике.',2008,10,'10000000-0000-4000-8000-000000000001',0,'https://storage.googleapis.com/gtv-videos-bucket/sample/BigBuckBunny.mp4','PUBLISHED',false),
('20000000-0000-4000-8000-000000000002','Sintel','Открытый короткометражный фильм о поисках дракона.',2010,15,'10000000-0000-4000-8000-000000000002',12,'https://storage.googleapis.com/gtv-videos-bucket/sample/Sintel.mp4','PUBLISHED',true),
('20000000-0000-4000-8000-000000000003','Tears of Steel','Запись для демонстрации скрытия черновиков.',2012,12,'10000000-0000-4000-8000-000000000002',12,'https://storage.googleapis.com/gtv-videos-bucket/sample/TearsOfSteel.mp4','DRAFT',true)
ON CONFLICT(id) DO NOTHING;
