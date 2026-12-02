"""Tests for the courseware sidebar progress card data."""

import ddt
import mock
from django.test import TestCase

from openedx.core.djangolib.testing.utils import skip_unless_lms
from openedx.features.pakx.lms.overrides.utils import (
    _get_progress_card_certificate,
    _get_progress_card_data,
    get_and_save_course_progress,
    get_course_progress_card_data
)
from student.tests.factories import UserFactory

COURSE_ID = 'course-v1:A+1+2024'


def _block_info(completed, total):
    return {'total_blocks': total, 'total_completed_blocks': completed}


@skip_unless_lms
@ddt.ddt
class ProgressCardDataTests(TestCase):
    """Tests for turning block counts into progress card data."""

    @ddt.data(
        (0, 12, 0, False),
        (5, 12, 42, False),
        (12, 12, 100, True),
        (249, 250, 99, False),
        (0, 0, 0, False),
    )
    @ddt.unpack
    def test_card_data(self, completed, total, progress, is_complete):
        assert _get_progress_card_data(_block_info(completed, total)) == {
            'progress': progress,
            'completed': completed,
            'total': total,
            'is_complete': is_complete,
        }

    def test_completed_never_exceeds_total(self):
        assert _get_progress_card_data(_block_info(14, 12)) == {
            'progress': 100,
            'completed': 12,
            'total': 12,
            'is_complete': True,
        }

    @mock.patch('openedx.features.pakx.lms.overrides.utils._get_progress_card_certificate')
    @mock.patch('openedx.features.pakx.lms.overrides.utils.get_progress_information')
    def test_get_course_progress_card_data(self, mock_progress_information, mock_certificate):
        mock_progress_information.return_value = _block_info(5, 12)
        request = mock.Mock()

        data = get_course_progress_card_data(request, COURSE_ID)

        mock_progress_information.assert_called_once_with(request, COURSE_ID)
        assert data['progress'] == 42
        assert data['completed'] == 5
        assert not data['show_certificate']
        assert data['certificate_url'] is None
        mock_certificate.assert_not_called()

    @mock.patch('openedx.features.pakx.lms.overrides.utils._get_progress_card_certificate')
    @mock.patch('openedx.features.pakx.lms.overrides.utils.get_progress_information')
    def test_complete_course_looks_up_certificate(self, mock_progress_information, mock_certificate):
        mock_progress_information.return_value = _block_info(12, 12)
        mock_certificate.return_value = (True, '/certificates/abc')
        request = mock.Mock()

        data = get_course_progress_card_data(request, COURSE_ID)

        mock_certificate.assert_called_once_with(request.user, COURSE_ID)
        assert data['show_certificate']
        assert data['certificate_url'] == '/certificates/abc'

    @mock.patch('openedx.features.pakx.lms.overrides.utils.get_progress_information')
    def test_get_and_save_course_progress_returns_card_data(self, mock_progress_information):
        mock_progress_information.return_value = _block_info(12, 12)
        user = UserFactory()

        data = get_and_save_course_progress(COURSE_ID, user.id)

        assert mock_progress_information.call_args[0][0].user == user
        assert data == {
            'progress': 100,
            'completed': 12,
            'total': 12,
            'is_complete': True,
            'show_certificate': False,
            'certificate_url': None,
        }


@skip_unless_lms
@ddt.ddt
@mock.patch('openedx.features.pakx.lms.overrides.utils.certs_api.certificate_downloadable_status')
@mock.patch('openedx.features.pakx.lms.overrides.utils.CourseOverview.get_from_id')
@mock.patch('openedx.features.pakx.lms.overrides.utils.CourseEnrollment.enrollment_mode_for_user')
class ProgressCardCertificateTests(TestCase):
    """Tests for offering the certificate on the progress card."""

    def setUp(self):
        super(ProgressCardCertificateTests, self).setUp()
        self.user = mock.Mock()

    @ddt.data(
        ('audit', True, True, {'is_downloadable': True, 'download_url': '/cert'}, (False, None)),
        ('verified', False, True, {'is_downloadable': True, 'download_url': '/cert'}, (False, None)),
        ('verified', True, False, {'is_downloadable': True, 'download_url': '/cert'}, (False, None)),
        ('verified', True, True, {'is_downloadable': False, 'download_url': None}, (True, None)),
        ('verified', True, True, {'is_downloadable': True, 'download_url': '/cert'}, (True, '/cert')),
        ('professional', True, True, {'is_downloadable': True, 'download_url': '/cert'}, (True, '/cert')),
    )
    @ddt.unpack
    def test_certificate(self, mode, is_active, has_active_certificate, certificate_status, expected,
                         mock_enrollment_mode, mock_course_overview, mock_downloadable_status):
        mock_enrollment_mode.return_value = (mode, is_active)
        mock_course_overview.return_value = mock.Mock(has_any_active_web_certificate=has_active_certificate)
        mock_downloadable_status.return_value = certificate_status

        assert _get_progress_card_certificate(self.user, COURSE_ID) == expected
