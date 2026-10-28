(() => {
                        const params = new URLSearchParams(window.location.search);

                        const tab =
                            ['agreements', 'templates'].includes(params.get('tab'))
                                ? params.get('tab')
                                : 'agreements';

                        const activeClass =
                            'text-xl font-bold text-[#1A1A1A] border-b-2 border-[#1A1A1A] pb-1 transition';

                        const inactiveClass =
                            'text-xl font-bold text-gray-400 hover:text-[#1A1A1A] border-b-2 border-transparent pb-1 transition';

                        document.getElementById('tab-agreements').className = inactiveClass;
                        document.getElementById('tab-templates').className = inactiveClass;
                        document.getElementById(`tab-${tab}`).className = activeClass;
                    })();
