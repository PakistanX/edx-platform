"""Tests for the ilmX course progress calculation (progress page, course cards, progress stats)."""

import ddt
from completion.models import BlockCompletion
from django.contrib.sites.models import Site
from django.test import TestCase, override_settings

from openedx.core.djangoapps.content.block_structure.api import update_course_in_cache
from openedx.core.djangolib.testing.utils import skip_unless_lms
from openedx.features.pakx.lms.overrides.utils import (
    _calculate_percentage,
    _calculate_progress_for_block,
    create_dummy_request,
    get_course_progress_percentage,
    get_progress_information
)
from student.tests.factories import CourseEnrollmentFactory, UserFactory
from xmodule.modulestore.tests.django_utils import ModuleStoreTestCase
from xmodule.modulestore.tests.factories import CourseFactory, ItemFactory


@skip_unless_lms
@ddt.ddt
class CalculatePercentageTests(TestCase):
    """Rounding rules for progress percentages."""

    @ddt.data(
        (0, 3, '0'),
        (1, 3, '33'),
        (2, 3, '67'),
        (3, 3, '100'),
        (199, 200, '99'),   # 99.5 must not round up to a "complete" 100
        (299, 300, '99'),
        (5, 4, '100'),      # more completions than counted blocks never exceeds 100
    )
    @ddt.unpack
    def test_percentage(self, completed, total, expected):
        assert _calculate_percentage(completed, total) == expected

    def test_no_blocks(self):
        assert _calculate_percentage(0, 0) == 0

    def test_progress_for_block(self):
        assert _calculate_progress_for_block({'total_blocks': 200, 'total_completed_blocks': 199}) == '99'
        assert _calculate_progress_for_block({'total_blocks': 200, 'total_completed_blocks': 200}) == '100'


@skip_unless_lms
# DISCOVER_URL is only set by deployment config; the URL conf needs it when it loads under lms.envs.test
@override_settings(DISCOVER_URL='https://discover.example.com')
class ProgressInformationTests(ModuleStoreTestCase):
    """Completed blocks are counted only among the blocks the learner can see."""

    def setUp(self):
        super(ProgressInformationTests, self).setUp()
        self.course = CourseFactory.create()
        chapter = ItemFactory.create(parent=self.course, category='chapter')
        sequential = ItemFactory.create(parent=chapter, category='sequential')
        vertical = ItemFactory.create(parent=sequential, category='vertical')
        self.html = ItemFactory.create(parent=vertical, category='html')
        self.problem = ItemFactory.create(parent=vertical, category='problem')
        hidden_vertical = ItemFactory.create(parent=sequential, category='vertical', visible_to_staff_only=True)
        self.hidden_html = ItemFactory.create(parent=hidden_vertical, category='html')

        self.user = UserFactory.create()
        CourseEnrollmentFactory.create(user=self.user, course_id=self.course.id)
        self.request = create_dummy_request(Site.objects.get_current(), self.user)

    def _complete(self, *blocks):
        for block in blocks:
            BlockCompletion.objects.create(
                user=self.user,
                context_key=self.course.id,
                block_key=block.location,
                block_type=block.location.block_type,
                completion=1.0,
            )

    def _info(self):
        return get_progress_information(self.request, str(self.course.id))

    def test_counts_visible_blocks(self):
        self._complete(self.html)
        info = self._info()
        assert info['total_blocks'] == 2
        assert info['total_completed_blocks'] == 1
        assert get_course_progress_percentage(self.request, str(self.course.id)) == '50'

    def test_hidden_block_completion_is_not_counted(self):
        # A completion on a block the learner cannot see must not stand in for a visible one.
        self._complete(self.html, self.hidden_html)
        info = self._info()
        assert info['total_blocks'] == 2
        assert info['total_completed_blocks'] == 1
        assert info['total_completed_block_types']['html'] == 1
        assert get_course_progress_percentage(self.request, str(self.course.id)) == '50'

    def test_new_block_brings_completed_learner_below_100(self):
        self._complete(self.html, self.problem, self.hidden_html)
        assert get_course_progress_percentage(self.request, str(self.course.id)) == '100'

        vertical = self.store.get_item(self.html.location).get_parent()
        ItemFactory.create(parent=vertical, category='html')
        update_course_in_cache(self.course.id)  # what a Studio publish does
        assert get_course_progress_percentage(self.request, str(self.course.id)) == '67'
