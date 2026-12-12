try {
  window.storyboard = await fetch('/manifest.json').then(r => {
    if (!r.ok) throw Error('Storyboard unavailable');
    return r.json();
  });
  if(window.storyboard.template_id==='magnetic_strip') await import('./magnetic_strip.js');
  else if(window.storyboard.template_id==='tape_shop') await import('./tape_scene.js');
  else await import(window.storyboard.kind === 'story' ? './story_scene.js' : './scene.js');
} catch (error) {
  const panel = document.querySelector('#error');
  panel.style.display = 'block';
  panel.textContent = error.message;
  throw error;
}
